-- Monthly net sales budget by country and product line
select
    row_number() over (order by month, country_code, product_line) as budget_id,
    month,
    country_code,
    product_line,
    budget_net_sales
from {{ source('raw', 'fct_budget') }}
