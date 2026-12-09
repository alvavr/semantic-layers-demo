-- One row per month, country, product line and channel: a reforecast replaces the previous figure.
select month, country_code, product_line, channel_code, budget_amount, updated_at
from {{ source('raw', 'budget') }}
qualify row_number() over (partition by month, country_code, product_line, channel_code order by updated_at desc) = 1
