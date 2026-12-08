-- Sales and budget have different grains (SKU vs product line): aggregate sales to the budget's grain first.
with actuals as (
    select sales_month as month, country_code, product_line, sum(net_sales_eur) as net_sales_eur
    from {{ ref('fct_sales') }}
    group by all
)
select
    b.budget_month as month,
    b.country_code,
    b.product_line,
    b.budget_net_sales_eur,
    coalesce(a.net_sales_eur, 0) as net_sales_eur,
    coalesce(a.net_sales_eur, 0) / nullif(b.budget_net_sales_eur, 0) as budget_attainment
from {{ ref('stg_budget') }} b
left join actuals a
    on a.month = b.budget_month and a.country_code = b.country_code and a.product_line = b.product_line
