-- One row per product line: lets sales and budget be combined by line and by category
select distinct product_line, category
from {{ source('raw', 'dim_product') }}
