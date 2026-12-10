-- Variant 3: MD5 text keys (dbt_utils.generate_surrogate_key), the typical dbt approach. Same lookups as variant 2.
select
    s.sales_line_id,
    {{ date_id('s.sale_date') }}                                              as date_id,
    {{ dbt_utils.generate_surrogate_key(['s.sku', 'p.valid_from']) }}         as product_md5,
    {{ dbt_utils.generate_surrogate_key(['s.customer_code']) }}               as customer_md5,
    {{ dbt_utils.generate_surrogate_key(['s.channel_code']) }}                as channel_md5,
    {{ dbt_utils.generate_surrogate_key(['s.country_code']) }}                as market_md5,
    s.units, s.gross_amount, s.discount_amount, s.sales_amount
from {{ ref('bench_sales_src') }} s
left join {{ ref('dim_product') }} p
       on p.sku = s.sku and s.sale_date >= p.valid_from and s.sale_date < p.valid_to
