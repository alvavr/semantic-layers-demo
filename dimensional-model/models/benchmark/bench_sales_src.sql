-- Benchmark input: the deduplicated source lines (natural keys), built once so that the three fact variants below
-- do exactly the same work except for the surrogate keys.
select * from {{ dedup_latest(ref('stg_sales'), 'sales_line_id') }}
