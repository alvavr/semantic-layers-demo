{#
  Incremental watermarks WITHOUT audit columns in the marts.

  The marts (dims and facts) contain only business columns. The incremental state lives in meta.etl_watermarks
  (created by on-run-start in dbt_project.yml): one row per model, source and run, with the window of source time
  that the run processed:

      low_watermark  < updated_at <= high_watermark        (minus the lookback, see below)

  * pre-hook  wm_open(): inserts the row of this run. high_watermark = max(updated_at) of the source NOW (captured
    before the model reads it, so rows arriving while the model runs are left for the next run); low_watermark =
    high_watermark of the last FINISHED run of this model and source (null on the first run or a full refresh).
  * the model filters its source with wm_window().
  * post-hook wm_close(): sets finished_at. Hooks run inside the model's transaction: if the model fails, the row is
    rolled back with it and the next run starts again from the previous watermark.

  Lookback: wm_window() reads updated_at > low_watermark - var('watermark_lookback') (default 1 hour). Rows committed
  late with an updated_at slightly older than the previous watermark are therefore picked up; rows already loaded are
  re-processed, which is harmless because every incremental model merges on its unique key.
#}

{% macro run_ts() -%}
    TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S.%f") }}'
{%- endmacro %}

{# pre-hook. high_from_ref: a model whose max(column) is the high watermark; or high_sql: any scalar SQL #}
{% macro wm_open(source_name, high_from_ref=none, column='updated_at', high_sql=none) -%}
    insert into meta.etl_watermarks
    select
        '{{ this.name }}', '{{ source_name }}', {{ run_ts() }},
        {% if is_incremental() -%}
        (select max(high_watermark) from meta.etl_watermarks
          where model_name = '{{ this.name }}' and source_name = '{{ source_name }}' and finished_at is not null),
        {%- else -%}
        null,
        {%- endif %}
        {% if high_sql %}({{ high_sql }}){% else %}(select max({{ column }}) from {{ ref(high_from_ref) }}){% endif %},
        null
{%- endmacro %}

{# the high watermark that another model reached in its last finished run (e.g. what dim_product has loaded) #}
{% macro wm_high_of(model_name, source_name) -%}
    select max(high_watermark) from meta.etl_watermarks
    where model_name = '{{ model_name }}' and source_name = '{{ source_name }}' and finished_at is not null
{%- endmacro %}

{# post-hook #}
{% macro wm_close() -%}
    update meta.etl_watermarks set finished_at = now()
    where model_name = '{{ this.name }}' and run_started_at = {{ run_ts() }}
{%- endmacro %}

{% macro _wm_value(column_name, source_name) -%}
    (select {{ column_name }} from meta.etl_watermarks
      where model_name = '{{ this.name }}' and source_name = '{{ source_name }}' and run_started_at = {{ run_ts() }})
{%- endmacro %}

{# filter for the source rows of this run #}
{% macro wm_window(column, source_name) -%}
    {{ column }} <= {{ _wm_value('high_watermark', source_name) }}
    {%- if is_incremental() %}
    and {{ column }} > coalesce({{ _wm_value('low_watermark', source_name) }}, TIMESTAMP '1900-01-01')
                       - INTERVAL '{{ var("watermark_lookback") }}'
    {%- endif %}
{%- endmacro %}
