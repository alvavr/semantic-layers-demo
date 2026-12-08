-- Incremental model: the first run builds the whole table; later runs only process the months that are new
-- (or the latest one again, in case it was still open). Useful when a fact table gets big.
{{
  config(
    materialized='incremental',
    unique_key=['sales_month', 'country_code', 'sku', 'channel']
  )
}}

select *
from {{ ref('int_sales_enriched') }}

{% if is_incremental() %}
  -- {{ this }} is the table already built: only take months from the latest one onwards
  where sales_month >= (select max(sales_month) from {{ this }})
{% endif %}
