-- Every customer_code seen in the sales, with the last time it was seen. dim_customer uses it to create
-- INFERRED members for customers whose master record hasn't arrived yet (late-arriving dimension).
-- Incremental by timestamp: only sales lines newer than the watermark are scanned.
{{ config(materialized='incremental', unique_key='customer_code', incremental_strategy='delete+insert') }}

select customer_code, max(updated_at) as last_seen_updated_at
from {{ ref('stg_sales') }}
where customer_code is not null
{% if is_incremental() %}
  and updated_at > {{ watermark('last_seen_updated_at') }}
{% endif %}
group by customer_code
