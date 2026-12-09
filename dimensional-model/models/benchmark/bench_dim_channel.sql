select
    channel_id,
    hash(channel_code)                                             as channel_h64,
    {{ dbt_utils.generate_surrogate_key(['channel_code']) }}       as channel_md5,
    * exclude (channel_id)
from {{ ref('dim_channel') }}
