-- Type 1 dimension with stable integer keys (a channel rename overwrites the name, channel_id stays).
{{ config(materialized='incremental', unique_key='channel_id', incremental_strategy='delete+insert', full_refresh=false) }}

with changed as (
    select * from {{ ref('stg_channels') }}
    {% if is_incremental() %} where updated_at > {{ watermark(where='channel_id > 0') }} {% endif %}
),
existing as ({{ existing_keys({'channel_id': 'INTEGER', 'channel_code': 'VARCHAR'}) }})

select
    {{ stable_key('channel_id', 'e.channel_id', 'c.channel_code') }}  as channel_id,
    c.channel_code,
    c.channel_name,
    c.channel_group,
    c.updated_at                                                       as source_updated_at,
    TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'     as _loaded_at
from changed c
left join existing e on e.channel_code = c.channel_code

{% if not is_incremental() %}
union all
select -1, 'N/A', 'Unknown', 'Unknown', null, TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'
{% endif %}
