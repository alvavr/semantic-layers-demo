-- "Surfboards" agrupa tres líneas de producto (no incluye quillas ni leashes, aunque sean hardgoods)
select
    sku,
    product_name,
    product_line,
    category,
    product_line in ('Shortboards', 'Longboards', 'Softtops') as is_surfboard
from {{ source('raw', 'dim_product') }}
