-- Budget fact at a COARSER grain than sales: month x market x product line x channel.
-- date_id points to the first day of the month; the product line uses the shrunken dimension dim_product_line.
-- Incremental by timestamp: a reforecast (newer updated_at) replaces the previous figure for that cell.
{{ config(
    materialized='incremental',
    unique_key=['date_id', 'market_id', 'product_line_id', 'channel_id'],
    incremental_strategy='delete+insert'
) }}

with changed as (
    select * from {{ ref('stg_budget') }}
    {% if is_incremental() %} where updated_at > {{ watermark() }} {% endif %}
)

select
    {{ date_id('b.month') }}               as date_id,
    coalesce(m.market_id, -1)              as market_id,
    coalesce(pl.product_line_id, -1)       as product_line_id,
    coalesce(ch.channel_id, -1)            as channel_id,
    b.budget_amount,
    b.updated_at                           as source_updated_at,
    TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}' as _loaded_at
from changed b
left join {{ ref('dim_market') }} m        on m.country_code = b.country_code
left join {{ ref('dim_product_line') }} pl on pl.product_line = b.product_line
left join {{ ref('dim_channel') }} ch      on ch.channel_code = b.channel_code
