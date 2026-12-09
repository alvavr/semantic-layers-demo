-- Rows committed LATE: source lines whose updated_at is just BEFORE the low watermark of fct_sales' last run (so a
-- plain "updated_at > watermark" filter would skip them forever), but that are not in the fact. The lookback window
-- (var watermark_lookback) exists to catch them. The check looks one day back, wider than the lookback, so that it
-- fails when the lookback is too short (e.g. run the incremental with --vars '{watermark_lookback: "0 seconds"}').
with last_run as (
    select low_watermark from meta.etl_watermarks
    where model_name = 'fct_sales' and source_name = 'sales' and finished_at is not null
    order by run_started_at desc limit 1
)
select s.sales_line_id, s.updated_at, l.low_watermark
from {{ ref('stg_sales') }} s, last_run l
where l.low_watermark is not null
  and s.updated_at > l.low_watermark - INTERVAL '1 day'
  and s.updated_at <= l.low_watermark
  and not exists (select 1 from {{ ref('fct_sales') }} f where f.sales_line_id = s.sales_line_id)
