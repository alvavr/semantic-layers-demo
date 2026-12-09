-- Customer dimension: type 1 (attributes overwritten) with stable integer keys and INFERRED MEMBERS.
--
-- Late-arriving dimension: a sale can reference a customer_code whose master record hasn't reached the source yet.
-- Instead of loading the fact with -1 (and having to fix it later), we insert an "inferred" row with placeholder
-- attributes and give it its definitive customer_id. When the real record arrives, the same row (same customer_id)
-- is overwritten: the facts already point to the right key and never need to be touched.
--
-- Special members: -1 = unknown (code present but invalid), -2 = not applicable (anonymous sale, no code).
{{ config(materialized='incremental', unique_key='customer_id', incremental_strategy='delete+insert', full_refresh=false) }}

with markets as (
    select country_code, country_name from {{ ref('stg_markets') }}
),
changed as (
    select customer_code, customer_name, country_code, segment, signup_date, updated_at, false as is_inferred
    from {{ ref('stg_customers') }}
    {% if is_incremental() %} where updated_at > {{ watermark(where='customer_id > 0 and not is_inferred') }} {% endif %}
),
existing as ({{ existing_keys({'customer_id': 'INTEGER', 'customer_code': 'VARCHAR'}) }}),
inferred as (
    select s.customer_code, 'Unknown (inferred)' as customer_name, 'Unknown' as country_code, 'Unknown' as segment,
           null::DATE as signup_date, null::TIMESTAMP as updated_at, true as is_inferred
    from {{ ref('int_sales_customer_codes') }} s
    where not exists (select 1 from existing e where e.customer_code = s.customer_code)
      and not exists (select 1 from {{ ref('stg_customers') }} c where c.customer_code = s.customer_code)
),
all_rows as (
    select * from changed
    union all
    select * from inferred
)

select
    {{ stable_key('customer_id', 'e.customer_id', 'a.customer_code') }}  as customer_id,
    a.customer_code,
    a.customer_name,
    a.country_code                                                        as customer_country_code,
    coalesce(m.country_name, 'Unknown')                                   as customer_country,
    a.segment,
    a.signup_date,
    a.is_inferred,
    a.updated_at                                                          as source_updated_at,
    TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'        as _loaded_at
from all_rows a
left join existing e on e.customer_code = a.customer_code
left join markets m on m.country_code = a.country_code

{% if not is_incremental() %}
union all
select -1, 'UNKNOWN', 'Unknown', 'Unknown', 'Unknown', 'Unknown', null, false, null,
       TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'
union all
select -2, 'N/A', 'Anonymous', 'Unknown', 'Unknown', 'Anonymous', null, false, null,
       TIMESTAMP '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'
{% endif %}
