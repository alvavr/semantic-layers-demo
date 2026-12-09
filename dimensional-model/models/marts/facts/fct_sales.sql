-- depends_on: {{ ref('dim_date') }}  (used only in the incremental branch; dbt must still build dim_date first)
-- Sales fact, grain: one row per sales line. It stores ONLY integer keys and additive numeric measures
-- (plus sales_line_id, a degenerate dimension used as the merge key, and two audit columns for the incremental load).
--
-- Incremental load (delete+insert on sales_line_id). Each run processes:
--   1. source lines with updated_at > watermark: new lines, late-arriving facts (old sale date, new updated_at)
--      and corrections; duplicates within the batch are removed (the newest updated_at wins);
--   2. lines previously loaded with an unknown member (-1): re-read from the source in case the dimension row has
--      arrived since (e.g. a new SKU);
--   3. lines whose product version changed because of a RETROACTIVE SCD2 change: re-keyed from the fact itself
--      (no need to re-read the 500M-row source).
-- The first run (or --full-refresh) loads everything.
{{ config(
    materialized='incremental',
    unique_key='sales_line_id',
    incremental_strategy='delete+insert',
    on_schema_change='fail'
) }}

{% set loaded_at %}TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'{% endset %}

with
{% if is_incremental() %}
last_load as (
    select max(source_updated_at) as watermark, max(_loaded_at) as loaded_at from {{ this }}
),
source_lines as (
    -- 1. new and changed lines
    select * from {{ ref('stg_sales') }}
    where updated_at > (select watermark from last_load)
    union all
    -- 2. lines loaded earlier with an unknown member, retried every run until their dimension row exists
    select * from {{ ref('stg_sales') }}
    where sales_line_id in (
        select sales_line_id from {{ this }}
        where product_id = -1 or customer_id = -1 or channel_id = -1 or market_id = -1
    )
),
{% else %}
source_lines as (
    select * from {{ ref('stg_sales') }}
),
{% endif %}

deduplicated as (
    select * from source_lines
    qualify row_number() over (partition by sales_line_id order by updated_at desc) = 1
),

looked_up as (
    select
        s.sales_line_id,
        {{ date_id('s.sale_date') }}                                              as date_id,
        coalesce(p.product_id, -1)                                                 as product_id,
        case when s.customer_code is null then -2 else coalesce(c.customer_id, -1) end as customer_id,
        coalesce(ch.channel_id, -1)                                                as channel_id,
        coalesce(m.market_id, -1)                                                  as market_id,
        s.units,
        s.gross_amount,
        s.discount_amount,
        s.sales_amount,
        s.updated_at                                                               as source_updated_at,
        {{ loaded_at }}                                                            as _loaded_at
    from deduplicated s
    -- SCD2 lookup: the version of the product that was valid on the SALE date (not on the load date)
    left join {{ ref('dim_product') }} p
           on p.sku = s.sku and s.sale_date >= p.valid_from and s.sale_date < p.valid_to
    left join {{ ref('dim_customer') }} c  on c.customer_code = s.customer_code
    left join {{ ref('dim_channel') }} ch  on ch.channel_code = s.channel_code
    left join {{ ref('dim_market') }} m    on m.country_code = s.country_code
)

{% if is_incremental() %}
,
-- 3. retroactive SCD2 changes: product versions written by this run of dim_product (new versions, or versions whose
-- range was shortened). From the earliest affected date onwards, re-point the existing facts of those SKUs.
changed_versions as (
    select sku, min(valid_from) as from_date
    from {{ ref('dim_product') }}
    where _loaded_at > (select loaded_at from last_load)
    group by sku
),
rekeyed as (
    select
        f.sales_line_id, f.date_id,
        coalesce(np.product_id, -1) as product_id,
        f.customer_id, f.channel_id, f.market_id,
        f.units, f.gross_amount, f.discount_amount, f.sales_amount,
        f.source_updated_at,
        {{ loaded_at }} as _loaded_at
    from {{ this }} f
    join {{ ref('dim_product') }} op on op.product_id = f.product_id
    join changed_versions cv         on cv.sku = op.sku
    join {{ ref('dim_date') }} d     on d.date_id = f.date_id
    left join {{ ref('dim_product') }} np
           on np.sku = op.sku and d.date >= np.valid_from and d.date < np.valid_to
    where d.date >= cv.from_date
      and np.product_id is distinct from f.product_id
      and f.sales_line_id not in (select sales_line_id from looked_up)
)
select * from looked_up
union all
select * from rekeyed
{% else %}
select * from looked_up
{% endif %}
