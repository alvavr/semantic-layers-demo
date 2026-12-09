{#
  Keep the newest row per key in a BIG relation, without a window over every row.

  `qualify row_number() over (partition by key order by updated_at desc) = 1` over 500M rows needs to partition and
  sort the whole table, and with DuckDB limited to <1 GB of RAM it failed with an Out of Memory error. Duplicates are
  rare, so: find the duplicated keys with a (spillable) hash aggregate on the key alone, let every other row pass
  through untouched (anti join), and run the window only on the few duplicated rows (semi join).
#}
{% macro dedup_latest(relation, key, order_by='updated_at desc') -%}
(
    with duplicated_keys as (
        select {{ key }} from {{ relation }} group by {{ key }} having count(*) > 1
    )
    select r.* from {{ relation }} r anti join duplicated_keys d on r.{{ key }} = d.{{ key }}
    union all
    select * from (
        select r.* from {{ relation }} r semi join duplicated_keys d on r.{{ key }} = d.{{ key }}
        qualify row_number() over (partition by r.{{ key }} order by r.{{ order_by }}) = 1
    )
)
{%- endmacro %}
