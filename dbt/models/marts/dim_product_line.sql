-- Una fila por línea de producto: permite cruzar ventas y presupuesto por línea y por categoría
select distinct product_line, category
from {{ source('raw', 'dim_product') }}
