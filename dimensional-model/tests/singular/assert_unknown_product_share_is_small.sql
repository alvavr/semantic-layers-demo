-- Facts with an unknown product (-1) are loaded, not dropped, but too many of them means a broken lookup
-- (e.g. a SKU format change in the source). Warn above 0.1% of the sales amount.
{{ config(severity='warn') }}
select
    sum(sales_amount) filter (where product_id = -1)  as unknown_amount,
    sum(sales_amount)                                 as total_amount
from {{ ref('fct_sales') }}
having sum(sales_amount) filter (where product_id = -1) > 0.001 * sum(sales_amount)
