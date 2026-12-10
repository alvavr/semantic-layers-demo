-- depends_on: {{ ref('dim_date') }} {{ ref('stg_product_versions') }}  (used only in the incremental branch; dbt must still build them first)
-- Sales fact, grain: one row per sales line. It stores ONLY integer keys and additive numeric measures, plus
-- sales_line_id (a degenerate dimension, the merge key). No audit columns: the incremental state (which window of
-- source time each run processed) lives in meta.etl_watermarks, see macros/watermarks.sql.
--
-- Incremental load: MERGE on sales_line_id by default (var fct_sales_strategy). Not delete+insert: in DuckDB a
-- DELETE needs memory for every row group it touches, and corrections spread over six years touch almost all ~4,100
-- row groups of the 500M-row fact; it ran out of memory with 750 MB and 1.2 GB, while MERGE worked with 750 MB.
-- See RESULTS.md. Each run processes:
--   1. source lines in this run's watermark window (updated_at > previous high watermark - lookback): new lines,
--      late-arriving facts (old sale date, new updated_at), corrections, and lines committed late with a slightly
--      older updated_at; duplicates within the batch are removed (the newest updated_at wins);
--   2. lines previously loaded with an unknown member (-1): re-read from the source in case the dimension row has
--      arrived since (e.g. a new SKU);
--   3. lines whose product version changed because of a RETROACTIVE SCD2 change: re-keyed from the fact itself
--      (no need to re-read the 500M-row source).
-- The first run (or --full-refresh) loads everything up to the high watermark.
{{ config(
    materialized='incremental',
    unique_key='sales_line_id',
    incremental_strategy=var('fct_sales_strategy'),
    on_schema_change='fail',
    pre_hook=[
        "{{ wm_open('sales', 'stg_sales') }}",
        "{{ wm_open('product_versions', high_sql=wm_high_of('dim_product', 'product_versions')) }}"
    ],
    post_hook="{{ wm_close() }}"
) }}

with
{% if is_incremental() %}
source_lines as (
    -- 1. new and changed lines (watermark window, with lookback)
    select * from {{ ref('stg_sales') }}
    where {{ wm_window('updated_at', 'sales') }}
    union all
    -- 2. lines loaded earlier with an unknown member, retried every run until their dimension row exists
    select * from {{ ref('stg_sales') }}
    where sales_line_id in (
        select sales_line_id from {{ this }}
        where product_id = -1 or customer_id = -1 or channel_id = -1 or market_id = -1
    )
),
deduplicated as (
    -- the batch is small: a window is fine
    select * from source_lines
    qualify row_number() over (partition by sales_line_id order by updated_at desc) = 1
),
{% else %}
deduplicated as (
    -- first run: 500M rows, deduplicated without a window over the whole table (see macros/dedup.sql)
    {% set window_rows %}(select * from {{ ref('stg_sales') }} where {{ wm_window('updated_at', 'sales') }}){% endset %}
    select * from {{ dedup_latest(window_rows, 'sales_line_id') }}
),
{% endif %}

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
        s.sales_amount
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
-- 3. retroactive SCD2 changes: product versions that reached the source since this model's last run (window
-- 'product_versions', bounded by what dim_product has already loaded). From the earliest effective date of the
-- changes onwards, re-point the existing facts of those SKUs to the version valid on their sale date.
changed_versions as (
    select sku, min(effective_from) as from_date
    from {{ ref('stg_product_versions') }}
    where {{ wm_window('updated_at', 'product_versions') }}
    group by sku
),
affected_product_ids as (
    -- every version (old or new) of the changed SKUs: a few rows, so the join below probes the big fact against a
    -- tiny hash table instead of building one on the fact
    select p.product_id, p.sku, cv.from_date
    from {{ ref('dim_product') }} p
    join changed_versions cv on cv.sku = p.sku
),
rekeyed as (
    select
        f.sales_line_id, f.date_id,
        coalesce(np.product_id, -1) as product_id,
        f.customer_id, f.channel_id, f.market_id,
        f.units, f.gross_amount, f.discount_amount, f.sales_amount
    from {{ this }} f
    join affected_product_ids a  on a.product_id = f.product_id
    join {{ ref('dim_date') }} d on d.date_id = f.date_id
    left join {{ ref('dim_product') }} np
           on np.sku = a.sku and d.date >= np.valid_from and d.date < np.valid_to
    where d.date >= a.from_date
      and np.product_id is distinct from f.product_id
),
combined as (
    select 1 as priority, * from looked_up
    union all
    select 2 as priority, * from rekeyed
)
-- a line that is both new in the source and re-keyed keeps the version just read from the source
select * exclude (priority) from combined
qualify row_number() over (partition by sales_line_id order by priority) = 1
{% else %}
select * from looked_up
{% endif %}
