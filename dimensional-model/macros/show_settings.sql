{# dbt run-operation show_settings: prints the DuckDB limits dbt is actually running with #}
{% macro show_settings() %}
  {% set r = run_query("select current_setting('memory_limit'), current_setting('threads'), current_setting('temp_directory')") %}
  {{ log("memory_limit=" ~ r[0][0] ~ " threads=" ~ r[0][1] ~ " temp_directory=" ~ r[0][2], info=True) }}
{% endmacro %}
