-- Type 1 dimension (attributes are overwritten), with stable integer keys: market_id never changes once assigned.
{{ config(materialized='incremental', unique_key='market_id', incremental_strategy='delete+insert', full_refresh=false) }}

with changed as (
    select * from {{ ref('stg_markets') }}
    {% if is_incremental() %} where updated_at > {{ watermark(where='market_id > 0') }} {% endif %}
),
existing as ({{ existing_keys({'market_id': 'INTEGER', 'country_code': 'VARCHAR'}) }})

select
    {{ stable_key('market_id', 'e.market_id', 'c.country_code') }}  as market_id,
    c.country_code,
    c.country_name,
    c.region,
    c.hemisphere,
    c.updated_at                                                     as source_updated_at,
    TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'   as _loaded_at
from changed c
left join existing e on e.country_code = c.country_code

{% if not is_incremental() %}
union all
select -1, 'N/A', 'Unknown', 'Unknown', 'Unknown', null, TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'
{% endif %}
