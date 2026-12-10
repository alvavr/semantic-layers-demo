-- Static, generated date dimension (2020-2027). date_id is an integer "smart key" (yyyymmdd): Kimball's one
-- accepted exception to meaningless surrogate keys, because dates never change and it makes partitioning easy.
with days as (
    select unnest(generate_series(DATE '2020-01-01', DATE '2027-12-31', INTERVAL 1 DAY))::DATE as date
)
select
    {{ date_id('date') }}                        as date_id,
    date,
    year(date)::SMALLINT                         as year,
    quarter(date)::SMALLINT                      as quarter,
    month(date)::SMALLINT                        as month,
    monthname(date)                              as month_name,
    strftime(date, '%Y-%m')                      as year_month,
    date_trunc('month', date)::DATE              as month_start,
    isodow(date)::SMALLINT                       as iso_day_of_week,
    dayname(date)                                as day_name,
    isodow(date) >= 6                            as is_weekend
from days

union all
-- unknown member: for facts whose date is missing or out of range
select -1, DATE '1900-01-01', 1900, 1, 1, 'Unknown', 'Unknown', DATE '1900-01-01', 1, 'Unknown', false
