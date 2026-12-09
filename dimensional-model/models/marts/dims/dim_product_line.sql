-- Shrunken rollup dimension (Kimball): the product line level of dim_product, so that the budget (which is planned
-- by product line, not by SKU) can share conformed attributes with the sales. Type 1, stable integer keys.
{{ config(materialized='incremental', unique_key='product_line_id', incremental_strategy='delete+insert', full_refresh=false) }}

with lines as (
    select product_line, any_value(category) as category, max(updated_at) as updated_at
    from {{ ref('stg_product_versions') }}
    group by product_line
),
changed as (
    select * from lines
    {% if is_incremental() %} where updated_at > {{ watermark(where='product_line_id > 0') }} {% endif %}
),
existing as ({{ existing_keys({'product_line_id': 'INTEGER', 'product_line': 'VARCHAR'}) }})

select
    {{ stable_key('product_line_id', 'e.product_line_id', 'c.product_line') }}  as product_line_id,
    c.product_line,
    c.category,
    c.updated_at                                                                  as source_updated_at,
    TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'                as _loaded_at
from changed c
left join existing e on e.product_line = c.product_line

{% if not is_incremental() %}
union all
select -1, 'Unknown', 'Unknown', null, TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'
{% endif %}
