select
    customer_id,
    hash(customer_code)                                            as customer_h64,
    {{ dbt_utils.generate_surrogate_key(['customer_code']) }}      as customer_md5,
    * exclude (customer_id)
from {{ ref('dim_customer') }}
