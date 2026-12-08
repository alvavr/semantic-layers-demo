-- "Surfboards" groups three product lines (it excludes fins and leashes, even though they are hardgoods)
select
    sku,
    product_name,
    product_line,
    category,
    product_line in ('Shortboards', 'Longboards', 'Softtops') as is_surfboard
from {{ source('raw', 'dim_product') }}
