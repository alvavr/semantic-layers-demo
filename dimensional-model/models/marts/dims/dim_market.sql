-- Type 1 dimension (attributes are overwritten), with stable integer keys: market_id never changes once assigned.
-- Incremental: only the source rows of this run's watermark window (macros/watermarks.sql); no audit columns here.
{{ config(
    materialized='incremental', unique_key='market_id', incremental_strategy='delete+insert', full_refresh=false,
    pre_hook="{{ wm_open('markets', 'stg_markets') }}", post_hook="{{ wm_close() }}"
) }}

with changed as (
    select * from {{ ref('stg_markets') }} where {{ wm_window('updated_at', 'markets') }}
),
existing as ({{ existing_keys({'market_id': 'INTEGER', 'country_code': 'VARCHAR'}) }})

select
    {{ stable_key('market_id', 'e.market_id', 'c.country_code') }}  as market_id,
    c.country_code,
    c.country_name,
    c.region,
    c.hemisphere
from changed c
left join existing e on e.country_code = c.country_code

{% if not is_incremental() %}
union all
select -1, 'N/A', 'Unknown', 'Unknown', 'Unknown'
{% endif %}
