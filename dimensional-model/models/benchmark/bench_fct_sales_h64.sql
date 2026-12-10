-- Variant 2: 64-bit hash keys (UBIGINT). Type 1 keys are computed from the natural key without any lookup;
-- the SCD2 product key still needs the version (valid_from), so the product lookup remains.
select
    s.sales_line_id,
    {{ date_id('s.sale_date') }}                     as date_id,
    hash(s.sku, p.valid_from)                         as product_h64,
    hash(s.customer_code)                             as customer_h64,
    hash(s.channel_code)                              as channel_h64,
    hash(s.country_code)                              as market_h64,
    s.units, s.gross_amount, s.discount_amount, s.sales_amount
from {{ ref('bench_sales_src') }} s
left join {{ ref('dim_product') }} p
       on p.sku = s.sku and s.sale_date >= p.valid_from and s.sale_date < p.valid_to
