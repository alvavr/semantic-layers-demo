select
    channel,
    description as channel_description
from {{ source('raw', 'dim_channel') }}
