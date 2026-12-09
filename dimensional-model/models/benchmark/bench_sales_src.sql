-- Benchmark input: the deduplicated source lines (natural keys), built once so that the three fact variants below
-- do exactly the same work except for the surrogate keys.
select *
from {{ ref('stg_sales') }}
qualify row_number() over (partition by sales_line_id order by updated_at desc) = 1
