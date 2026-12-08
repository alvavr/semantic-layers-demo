select
    cast(month as date)        as sales_month,
    country_code,
    sku,
    channel,
    units,
    cast(net_sales as double)  as net_sales_eur
from {{ source('raw', 'fct_sales') }}
