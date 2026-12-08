select
    sku,
    product_name,
    product_line,
    category,
    list_price_eur,
    product_line in ('Shortboards', 'Longboards', 'Softtops') as is_surfboard
from {{ ref('stg_products') }}
