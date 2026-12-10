-- Every customer_code seen in the sales. dim_customer uses it to create INFERRED members for customers whose master
-- record hasn't arrived yet (late-arriving dimension).
-- Incremental by timestamp: only the sales lines of this run's watermark window are scanned (see macros/watermarks.sql).
{{ config(
    materialized='incremental', unique_key='customer_code', incremental_strategy='delete+insert',
    pre_hook="{{ wm_open('sales', 'stg_sales') }}",
    post_hook="{{ wm_close() }}"
) }}

select distinct customer_code
from {{ ref('stg_sales') }}
where customer_code is not null
  and {{ wm_window('updated_at', 'sales') }}
