select
    sku,
    product_name,
    product_line,
    category,
    cast(list_price as double) as list_price_eur
from {{ source('raw', 'dim_product') }}
