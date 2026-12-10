-- Product dimension, SCD TYPE 2: one row per version of a SKU, valid in [valid_from, valid_to).
--
-- The history is built from the BUSINESS effective date of each version (effective_from), not from the load time.
-- That's what makes RETROACTIVE changes work: a version loaded today with an effective date in the past is inserted
-- in the middle of the history, the previous version's valid_to is shortened, and fct_sales re-points the facts of
-- the affected period to the new version (see fct_sales).
--
-- Stable keys: a version is identified by (sku, valid_from). An existing version keeps its product_id even if its
-- valid_to or attributes change (a correction); only brand-new versions get new ids. Only new or changed versions
-- are written. No audit columns: the incremental window lives in meta.etl_watermarks (macros/watermarks.sql).
{{ config(
    materialized='incremental', unique_key='product_id', incremental_strategy='delete+insert', full_refresh=false,
    pre_hook="{{ wm_open('product_versions', 'stg_product_versions') }}", post_hook="{{ wm_close() }}"
) }}

with
changed_skus as (
    select distinct sku from {{ ref('stg_product_versions') }}
    where {{ wm_window('updated_at', 'product_versions') }}
),
versions as (
    -- the WHOLE history of every changed SKU is recomputed (it's small), so valid_to is always consistent
    select
        v.sku, v.product_name, v.product_line, v.category, v.list_price,
        v.effective_from                                                                       as valid_from,
        lead(v.effective_from, 1, DATE '{{ var("end_of_time") }}') over (partition by v.sku order by v.effective_from) as valid_to,
        row_number() over (partition by v.sku order by v.effective_from)                       as version_number
    from {{ ref('stg_product_versions') }} v
    where v.sku in (select sku from changed_skus)
),
existing as (
    {% if is_incremental() %}
    select * from {{ this }} where product_id > 0
    {% else %}
    select null::INTEGER as product_id, null::VARCHAR as sku, null::VARCHAR as product_name, null::VARCHAR as product_line,
           null::VARCHAR as category, null::DECIMAL(10, 2) as list_price, null::DATE as valid_from, null::DATE as valid_to,
           null::BOOLEAN as is_current, null::INTEGER as version_number
    where false
    {% endif %}
),
new_or_changed as (
    select v.*, e.product_id as existing_id
    from versions v
    left join existing e on e.sku = v.sku and e.valid_from = v.valid_from
    where e.product_id is null                                 -- a new version
       or e.valid_to <> v.valid_to                             -- its range was shortened by a retroactive version
       or e.version_number <> v.version_number
       or (e.product_name, e.product_line, e.category, e.list_price)
          is distinct from (v.product_name, v.product_line, v.category, v.list_price)   -- a correction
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
    version_number::INTEGER                                            as version_number
from new_or_changed

{% if not is_incremental() %}
union all
select -1, 'UNKNOWN', 'Unknown', 'Unknown', 'Unknown', null, DATE '1900-01-01', DATE '{{ var("end_of_time") }}', true, 1
{% endif %}
