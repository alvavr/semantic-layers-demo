-- Monthly sales by country, SKU and channel.
-- Adds the product line (to combine with the budget, which is by line)
-- and the summer season, which depends on the hemisphere:
--   north: Jun-Aug of the year (e.g. '2025');  south: Dec-Feb (e.g. '2024/25' = Dec 2024 to Feb 2025)
with sales as (
    select s.*, p.product_line, m.hemisphere
    from {{ source('raw', 'fct_sales') }} s
    join {{ source('raw', 'dim_product') }} p using (sku)
    join {{ source('raw', 'dim_market') }} m using (country_code)
)
select
    row_number() over (order by month, country_code, sku, channel) as sale_id,
    month,
    country_code,
    sku,
    channel,
    product_line,
    units,
    net_sales,
    case
        when hemisphere = 'Northern' and month(month) between 6 and 8
            then cast(year(month) as varchar)
        when hemisphere = 'Southern' and month(month) = 12
            then cast(year(month) as varchar) || '/' || right(cast(year(month) + 1 as varchar), 2)
        when hemisphere = 'Southern' and month(month) in (1, 2)
            then cast(year(month) - 1 as varchar) || '/' || right(cast(year(month) as varchar), 2)
    end as summer_season
from sales
