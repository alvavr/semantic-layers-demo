-- Intermediate: joins and business logic that several marts reuse.
select
    s.sales_month,
    s.country_code,
    m.country_name,
    m.region,
    m.hemisphere,
    s.sku,
    p.product_name,
    p.product_line,
    p.category,
    s.channel,
    g.channel_group,
    s.units,
    s.net_sales_eur,
    {{ summer_season('s.sales_month', 'm.hemisphere') }} as summer_season
from {{ ref('stg_sales') }} s
join {{ ref('stg_markets') }} m using (country_code)
join {{ ref('stg_products') }} p using (sku)
join {{ ref('channel_groups') }} g using (channel)
