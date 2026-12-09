-- Type 1 dimension with stable integer keys (a channel rename overwrites the name, channel_id stays).
{{ config(
    materialized='incremental', unique_key='channel_id', incremental_strategy='delete+insert', full_refresh=false,
    pre_hook="{{ wm_open('channels', 'stg_channels') }}", post_hook="{{ wm_close() }}"
) }}

with changed as (
    select * from {{ ref('stg_channels') }} where {{ wm_window('updated_at', 'channels') }}
),
existing as ({{ existing_keys({'channel_id': 'INTEGER', 'channel_code': 'VARCHAR'}) }})

select
    {{ stable_key('channel_id', 'e.channel_id', 'c.channel_code') }}  as channel_id,
    c.channel_code,
    c.channel_name,
    c.channel_group
from changed c
left join existing e on e.channel_code = c.channel_code

{% if not is_incremental() %}
union all
select -1, 'N/A', 'Unknown', 'Unknown'
{% endif %}
