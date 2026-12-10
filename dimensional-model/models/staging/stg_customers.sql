-- One row per customer: the newest record wins (the source has duplicates).
-- Nulls are replaced here so that the dimension never has null attributes (they'd vanish from BI filters).
select
    customer_code,
    coalesce(customer_name, 'Unknown')  as customer_name,
    coalesce(country_code, 'Unknown')   as country_code,
    coalesce(segment, 'Unknown')        as segment,
    signup_date,
    updated_at
from {{ source('raw', 'customers') }}
where customer_code is not null
qualify row_number() over (partition by customer_code order by updated_at desc) = 1
