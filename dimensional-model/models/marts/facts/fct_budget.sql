-- Budget fact at a COARSER grain than sales: month x market x product line x channel.
-- date_id points to the first day of the month; the product line uses the shrunken dimension dim_product_line.
-- Incremental by timestamp (window in meta.etl_watermarks): a reforecast replaces the previous figure for that cell.
{{ config(
    materialized='incremental',
    unique_key=['date_id', 'market_id', 'product_line_id', 'channel_id'],
    incremental_strategy='delete+insert',
    pre_hook="{{ wm_open('budget', 'stg_budget') }}", post_hook="{{ wm_close() }}"
) }}

with changed as (
    select * from {{ ref('stg_budget') }} where {{ wm_window('updated_at', 'budget') }}
)

select
    {{ date_id('b.month') }}               as date_id,
    coalesce(m.market_id, -1)              as market_id,
    coalesce(pl.product_line_id, -1)       as product_line_id,
    coalesce(ch.channel_id, -1)            as channel_id,
    b.budget_amount
from changed b
left join {{ ref('dim_market') }} m        on m.country_code = b.country_code
left join {{ ref('dim_product_line') }} pl on pl.product_line = b.product_line
left join {{ ref('dim_channel') }} ch      on ch.channel_code = b.channel_code
