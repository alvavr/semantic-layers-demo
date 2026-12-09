-- Variant 1: INTEGER surrogate keys. Every key needs a lookup (join) against its dimension at load time.
select
    s.sales_line_id,
    {{ date_id('s.sale_date') }}                                                    as date_id,
    coalesce(p.product_id, -1)                                                       as product_id,
    case when s.customer_code is null then -2 else coalesce(c.customer_id, -1) end   as customer_id,
    coalesce(ch.channel_id, -1)                                                      as channel_id,
    coalesce(m.market_id, -1)                                                        as market_id,
    s.units, s.gross_amount, s.discount_amount, s.sales_amount
from {{ ref('bench_sales_src') }} s
left join {{ ref('dim_product') }} p
       on p.sku = s.sku and s.sale_date >= p.valid_from and s.sale_date < p.valid_to
left join {{ ref('dim_customer') }} c on c.customer_code = s.customer_code
left join {{ ref('dim_channel') }} ch on ch.channel_code = s.channel_code
left join {{ ref('dim_market') }} m   on m.country_code = s.country_code
