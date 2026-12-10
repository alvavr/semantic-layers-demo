select channel_code, channel_name, channel_group, updated_at
from {{ source('raw', 'channels') }}
qualify row_number() over (partition by channel_code order by updated_at desc) = 1
