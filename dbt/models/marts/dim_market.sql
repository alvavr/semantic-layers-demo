select country_code, country, region, hemisphere
from {{ source('raw', 'dim_market') }}
