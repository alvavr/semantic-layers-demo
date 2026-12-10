"""Prints the evidence that the "real life" problems were handled (run after the batch 1 incremental build).

Usage (from dimensional-model/): uv run scripts/demo_checks.py [before]
  before: only the checks that are interesting to compare before/after batch 1 (run it after the initial build)
"""

import os
import sys
from pathlib import Path

import duckdb

DB = Path(os.environ.get("DM_DB", Path(__file__).resolve().parent.parent / "data" / "dimensional.duckdb")).resolve()
con = duckdb.connect(str(DB), read_only=True)
con.execute(f"SET memory_limit='{os.environ.get('DM_MEMORY_LIMIT', '1500MB')}'; SET threads={os.environ.get('DM_THREADS', '4')}")
con.execute(f"SET temp_directory='{DB.parent / 'tmp'}'")

CHECKS = {
    "Row counts (source vs star schema)": """
        select 'raw.sales (with duplicates and corrections)' as t, count(*) as n from raw.sales
        union all select 'distinct source lines', count(distinct sales_line_id) from raw.sales
        union all select 'dw.fct_sales', count(*) from dw.fct_sales
        union all select 'dw.dim_customer', count(*) from dw.dim_customer
        union all select 'dw.dim_product (versions)', count(*) from dw.dim_product
        union all select 'dw.fct_budget', count(*) from dw.fct_budget""",
    "Retroactive SCD2 change: WS-001-001 got a version effective 2025-03-01, loaded on 2026-11-20": """
        select product_id, sku, list_price, valid_from, valid_to, is_current, version_number
        from dw.dim_product where sku = 'WS-001-001' order by valid_from""",
    "... and its facts point to the version valid on each sale date": """
        select p.product_id, p.valid_from, p.valid_to, min(d.date) as first_sale, max(d.date) as last_sale,
               count(*) as lines
        from dw.fct_sales f join dw.dim_product p using (product_id) join dw.dim_date d using (date_id)
        where p.sku = 'WS-001-001' group by all order by p.valid_from""",
    "In-place correction: FL-003-001 initial version (same product_id, corrected price)": """
        select product_id, sku, list_price, valid_from, valid_to
        from dw.dim_product where sku = 'FL-003-001' order by valid_from""",
    "Late-arriving product: SB-NEW-00x sales were loaded with -1 in batch 0 and re-keyed in batch 1": """
        select p.product_id, p.sku, count(*) as lines, sum(f.sales_amount) as sales
        from dw.fct_sales f join dw.dim_product p using (product_id)
        where p.sku like 'SB-NEW%' or f.product_id = -1 group by all order by all""",
    "Inferred customers (late-arriving dimension): still inferred after batch 1": """
        select is_inferred, count(*) as customers from dw.dim_customer group by all order by all""",
    "Special members used by the facts": """
        select 'customer -2 (anonymous)' as member, count(*) filter (where customer_id = -2) as lines from dw.fct_sales
        union all select 'customer -1 (unknown)', count(*) filter (where customer_id = -1) from dw.fct_sales
        union all select 'product -1 (unknown)', count(*) filter (where product_id = -1) from dw.fct_sales""",
    "Duplicates and corrections in the source (same sales_line_id more than once)": """
        select count(*) as duplicated_ids, sum(n) as source_rows
        from (select sales_line_id, count(*) as n from raw.sales group by 1 having count(*) > 1)""",
    "Late-arriving facts: lines sold in October but written to the source in November": """
        select count(*) as lines, min(sale_ts)::DATE as first_sale, max(sale_ts)::DATE as last_sale
        from raw.sales where updated_at >= TIMESTAMP '2026-11-01' and sale_ts < TIMESTAMP '2026-11-01'
          and updated_at - sale_ts between INTERVAL 20 DAY and INTERVAL 41 DAY""",
    "Type 1 change: channel ECO renamed (same channel_id)": """
        select channel_id, channel_code, channel_name from dw.dim_channel order by channel_id""",
    "Incremental state: meta.etl_watermarks of fct_sales (the marts have no audit columns)": """
        select model_name, source_name, run_started_at, low_watermark, high_watermark, finished_at is not null as finished
        from meta.etl_watermarks where model_name = 'fct_sales' order by run_started_at, source_name""",
    "Lookback: line 900000000001 was committed with an updated_at older than the previous watermark": """
        with w as (select low_watermark from meta.etl_watermarks
                   where model_name = 'fct_sales' and source_name = 'sales' and finished_at is not null
                   order by run_started_at desc limit 1)
        select s.sales_line_id, s.updated_at, w.low_watermark as previous_watermark,
               s.updated_at <= w.low_watermark as missed_without_lookback,
               s.updated_at > w.low_watermark - INTERVAL '1 hour' as inside_1h_lookback,
               exists (select 1 from dw.fct_sales f where f.sales_line_id = s.sales_line_id) as in_fct_sales
        from raw.sales s, w where s.sales_line_id = 900000000001""",
    "Drill-across: budget vs actual by product line for 2026 (conformed dims, two grains)": """
        with actual as (
            select pl.product_line, sum(f.sales_amount) as actual
            from dw.fct_sales f join dw.dim_product p using (product_id) join dw.dim_date d using (date_id)
            join dw.dim_product_line pl on pl.product_line = p.product_line
            where d.year = 2026 group by all),
        budget as (
            select pl.product_line, sum(b.budget_amount) as budget
            from dw.fct_budget b join dw.dim_product_line pl using (product_line_id) join dw.dim_date d using (date_id)
            where d.year = 2026 and d.month <= 11 group by all)
        select product_line, round(actual) as actual, round(budget) as budget, round(actual / budget, 3) as attainment
        from actual full join budget using (product_line) order by product_line""",
}

BEFORE = ["Retroactive", "... and its", "In-place", "Late-arriving product", "Inferred", "Special"]
before = len(sys.argv) > 1 and sys.argv[1] == "before"
for title, sql in CHECKS.items():
    if before and not any(title.startswith(b) for b in BEFORE):
        continue
    print(f"\n## {title}")
    print(con.sql(sql))
