-- Ventas mensuales por país, SKU y canal.
-- Se añade la línea de producto (para cruzar con el presupuesto, que va por línea)
-- y la temporada de verano, que depende del hemisferio:
--   norte: jun-ago del año (p. ej. '2025');  sur: dic-feb (p. ej. '2024/25' = dic-2024 a feb-2025)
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
