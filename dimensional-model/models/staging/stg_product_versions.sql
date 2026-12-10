-- One row per (sku, effective_from): if a version was corrected, the newest record wins.
select sku, product_name, product_line, category, list_price, effective_from, updated_at
from {{ source('raw', 'product_versions') }}
qualify row_number() over (partition by sku, effective_from order by updated_at desc) = 1
