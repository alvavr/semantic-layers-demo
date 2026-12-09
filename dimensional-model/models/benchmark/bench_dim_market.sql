select
    market_id,
    hash(country_code)                                             as market_h64,
    {{ dbt_utils.generate_surrogate_key(['country_code']) }}       as market_md5,
    * exclude (market_id)
from {{ ref('dim_market') }}
