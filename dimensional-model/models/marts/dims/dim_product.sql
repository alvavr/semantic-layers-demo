-- Product dimension, SCD TYPE 2: one row per version of a SKU, valid in [valid_from, valid_to).
--
-- The history is built from the BUSINESS effective date of each version (effective_from), not from the load time.
-- That's what makes RETROACTIVE changes work: a version loaded today with an effective date in the past is inserted
-- in the middle of the history, the previous version's valid_to is shortened, and fct_sales re-points the facts of
-- the affected period to the new version (see fct_sales).
--
-- Stable keys: a version is identified by (sku, valid_from). An existing version keeps its product_id even if its
-- valid_to or attributes change (a correction); only brand-new versions get new ids. Only new or changed versions
-- are written, and they get _loaded_at = this run, which is how fct_sales knows what to re-key.
{{ config(materialized='incremental', unique_key='product_id', incremental_strategy='delete+insert', full_refresh=false) }}

with
{% if is_incremental() %}
changed_skus as (
    select distinct sku from {{ ref('stg_product_versions') }}
    where updated_at > {{ watermark(where='product_id > 0') }}
),
{% endif %}
versions as (
    -- the WHOLE history of every changed SKU is recomputed (it's small), so valid_to is always consistent
    select
        v.sku, v.product_name, v.product_line, v.category, v.list_price,
        v.effective_from                                                                       as valid_from,
        lead(v.effective_from, 1, DATE '{{ var("end_of_time") }}') over (partition by v.sku order by v.effective_from) as valid_to,
        row_number() over (partition by v.sku order by v.effective_from)                       as version_number,
        v.updated_at,
        md5(concat_ws('|', v.product_name, v.product_line, v.category, v.list_price))          as attributes_hash
    from {{ ref('stg_product_versions') }} v
    {% if is_incremental() %} where v.sku in (select sku from changed_skus) {% endif %}
),
existing as (
    {% if is_incremental() %}
    select product_id, sku, valid_from, valid_to, version_number, attributes_hash from {{ this }} where product_id > 0
    {% else %}
    select null::INTEGER as product_id, null::VARCHAR as sku, null::DATE as valid_from, null::DATE as valid_to,
           null::BIGINT as version_number, null::VARCHAR as attributes_hash where false
    {% endif %}
),
new_or_changed as (
    select v.*, e.product_id as existing_id
    from versions v
    left join existing e on e.sku = v.sku and e.valid_from = v.valid_from
    where e.product_id is null                         -- a new version
       or e.valid_to <> v.valid_to                     -- its range was shortened by a retroactive version
       or e.attributes_hash <> v.attributes_hash       -- a correction of the attributes
       or e.version_number <> v.version_number
)

select
    {{ stable_key('product_id', 'existing_id', 'sku, valid_from') }}  as product_id,
    sku,
    product_name,
    product_line,
    category,
    list_price,
    valid_from,
    valid_to,
    valid_to = DATE '{{ var("end_of_time") }}'                         as is_current,
    version_number::INTEGER                                            as version_number,
    attributes_hash,
    updated_at                                                         as source_updated_at,
    TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'     as _loaded_at
from new_or_changed

{% if not is_incremental() %}
union all
select -1, 'UNKNOWN', 'Unknown', 'Unknown', 'Unknown', null, DATE '1900-01-01', DATE '{{ var("end_of_time") }}', true, 1,
       null, null, TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'
{% endif %}
