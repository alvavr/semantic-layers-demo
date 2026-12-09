{#
  Stable integer surrogate keys (Kimball style) in dbt.

  An incremental dimension only writes NEW or CHANGED rows. Rows that already exist keep their key (we look it up in
  {{ this }}); new rows get max(existing key) + row_number(). Keys therefore never change between runs, which is what
  lets the fact table store a small integer instead of the natural key.

  stable_key('customer_id', 'e.customer_id', 'c.customer_code')
    → coalesce(e.customer_id, <max id> + row_number() over (partition by e.customer_id is null order by c.customer_code))
#}
{% macro stable_key(key_column, existing_key, order_by) -%}
    coalesce(
        {{ existing_key }},
        {% if is_incremental() -%}
            (select coalesce(max({{ key_column }}), 0) from {{ this }})
        {%- else -%}
            0
        {%- endif %}
        + row_number() over (partition by {{ existing_key }} is null order by {{ order_by }})
    )::INTEGER
{%- endmacro %}

{#
  The rows already in the dimension (only their keys), or an empty relation on the first run / a full refresh.
  columns: dict name → DuckDB type, e.g. {'customer_id': 'INTEGER', 'customer_code': 'VARCHAR'}
#}
{% macro existing_keys(columns) -%}
    {% if is_incremental() -%}
        select {{ columns.keys() | join(', ') }} from {{ this }} where {{ (columns.keys() | list)[0] }} > 0
    {%- else -%}
        select {% for name, type in columns.items() %}null::{{ type }} as {{ name }}{{ ", " if not loop.last }}{% endfor %} where false
    {%- endif %}
{%- endmacro %}

{# Integer "smart key" of the date dimension: 2026-11-30 → 20261130 #}
{% macro date_id(date_expr) -%}
    (year({{ date_expr }}) * 10000 + month({{ date_expr }}) * 100 + day({{ date_expr }}))::INTEGER
{%- endmacro %}

{# Incremental watermark: the latest source timestamp already loaded into {{ this }} #}
{% macro watermark(column='source_updated_at', where='true') -%}
    (select coalesce(max({{ column }}), TIMESTAMP '1900-01-01') from {{ this }} where {{ where }})
{%- endmacro %}
