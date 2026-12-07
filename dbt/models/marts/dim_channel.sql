-- DTC (direct-to-consumer) = tiendas propias + tienda online; sell-in = venta a surf shops independientes
select
    channel,
    description,
    case when channel = 'Wholesale' then 'Sell-in' else 'DTC' end as channel_group
from {{ source('raw', 'dim_channel') }}
