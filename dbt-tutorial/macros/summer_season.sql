{#
  Summer season label, which depends on the hemisphere:
    north: June to August, labeled by year (e.g. '2025')
    south: December to February, labeled across years (e.g. '2024/25' = Dec 2024 to Feb 2025)
  A macro keeps this rule in one place, so every model that needs it uses the same definition.
#}
{% macro summer_season(month_column, hemisphere_column) %}
    case
        when {{ hemisphere_column }} = 'Northern' and month({{ month_column }}) between 6 and 8
            then cast(year({{ month_column }}) as varchar)
        when {{ hemisphere_column }} = 'Southern' and month({{ month_column }}) = 12
            then cast(year({{ month_column }}) as varchar) || '/' || right(cast(year({{ month_column }}) + 1 as varchar), 2)
        when {{ hemisphere_column }} = 'Southern' and month({{ month_column }}) in (1, 2)
            then cast(year({{ month_column }}) - 1 as varchar) || '/' || right(cast(year({{ month_column }}) as varchar), 2)
    end
{% endmacro %}
