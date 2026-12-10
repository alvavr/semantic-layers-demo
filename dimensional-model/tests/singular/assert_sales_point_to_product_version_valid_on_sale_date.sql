-- Every sale must point to the product version that was valid on the sale date. This is what breaks silently when
-- a retroactive SCD2 change is loaded and the facts are not re-keyed.
select f.sales_line_id, f.product_id, d.date, p.sku, p.valid_from, p.valid_to
from {{ ref('fct_sales') }} f
join {{ ref('dim_date') }} d    on d.date_id = f.date_id
join {{ ref('dim_product') }} p on p.product_id = f.product_id
where f.product_id > 0
  and not (d.date >= p.valid_from and d.date < p.valid_to)
