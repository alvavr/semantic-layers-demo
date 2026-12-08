-- DTC (direct-to-consumer) = own stores + online store; sell-in = sales to independent surf shops
select
    channel,
    description,
    case when channel = 'Wholesale' then 'Sell-in' else 'DTC' end as channel_group
from {{ source('raw', 'dim_channel') }}
