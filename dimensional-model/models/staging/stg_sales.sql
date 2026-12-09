-- 1:1 with the source (500M rows at full scale): no deduplication here, because a window over the whole table on
-- every read would be expensive. fct_sales deduplicates only the rows it processes (see the model).
select
    sales_line_id,
    sale_ts::DATE    as sale_date,
    sku,
    customer_code,
    channel_code,
    country_code,
    units,
    gross_amount,
    discount_amount,
    sales_amount,
    updated_at
from {{ source('raw', 'sales') }}
