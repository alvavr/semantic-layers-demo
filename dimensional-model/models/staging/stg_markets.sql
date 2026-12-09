select country_code, country_name, region, hemisphere, updated_at
from {{ source('raw', 'markets') }}
qualify row_number() over (partition by country_code order by updated_at desc) = 1
