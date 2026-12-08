select
    cast(month as date)               as budget_month,
    country_code,
    product_line,
    cast(budget_net_sales as double)  as budget_net_sales_eur
from {{ source('raw', 'fct_budget') }}
