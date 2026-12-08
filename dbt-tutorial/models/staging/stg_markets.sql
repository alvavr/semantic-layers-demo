-- Staging: one model per source table. Rename, cast and clean; no business logic yet.
select
    country_code,
    country      as country_name,
    region,
    hemisphere
from {{ source('raw', 'dim_market') }}
