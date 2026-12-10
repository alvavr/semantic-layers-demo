-- Shrunken rollup dimension (Kimball): the product line level of dim_product, so that the budget (which is planned
-- by product line, not by SKU) can share conformed attributes with the sales. Type 1, stable integer keys.
{{ config(
    materialized='incremental', unique_key='product_line_id', incremental_strategy='delete+insert', full_refresh=false,
    pre_hook="{{ wm_open('product_versions', 'stg_product_versions') }}", post_hook="{{ wm_close() }}"
) }}

with lines as (
    select product_line, any_value(category) as category, max(updated_at) as updated_at
    from {{ ref('stg_product_versions') }}
    group by product_line
),
changed as (
    select * from lines where {{ wm_window('updated_at', 'product_versions') }}
),
existing as ({{ existing_keys({'product_line_id': 'INTEGER', 'product_line': 'VARCHAR'}) }})

select
    {{ stable_key('product_line_id', 'e.product_line_id', 'c.product_line') }}  as product_line_id,
    c.product_line,
    c.category
from changed c
left join existing e on e.product_line = c.product_line

{% if not is_incremental() %}
union all
select -1, 'Unknown', 'Unknown'
{% endif %}
