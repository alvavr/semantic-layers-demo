"""Seeded, scalable generator of the Swell Co. *source system* for the dimensional-model project.

It writes raw tables (schema `raw`) into dimensional-model/data/dimensional.duckdb. DuckDB SQL does the heavy lifting
(`range()` + hash-based pseudo-random numbers), so 500 million sales lines are generated without Python loops.
It is deterministic: the same --rows and --seed always produce the same data (on the same DuckDB version).

Two steps simulate two loads of the source system:

  init    batch 0: history from 2021-01-01 to 2026-10-31 (the initial load)
  batch1  batch 1: what changed during November 2026 (the first incremental load), including the "real life" problems:
            - new sales lines for November 2026
            - late-arriving facts: October sales lines that only reach the source in November
            - corrections of old lines (re-sent with a newer updated_at) and exact duplicates
            - a RETROACTIVE product change: a new price version of WS-001-001 effective 2025-03-01, loaded today
            - an in-place correction of an existing version (FL-003-001, same effective date, other price)
            - late-arriving dimensions: 3 new SKUs (SB-NEW-00x) and ~0.1% of customers whose records arrive only now,
              although their sales were already loaded in batch 0
            - type 1 changes (customer segment, channel name) and a budget reforecast
            - a LATE COMMIT: line 900000000001, whose updated_at is 30 minutes older than the newest updated_at of
              batch 0 (the watermark of the first load); only the incremental lookback window picks it up

Usage (from the repository root):
  uv run dimensional-model/scripts/generate.py init --rows 5000000
  uv run dimensional-model/scripts/generate.py batch1
"""

import argparse
import os
import time
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent.parent
DB = Path(os.environ.get("DM_DB", HERE / "data" / "dimensional.duckdb")).resolve()
TMP = HERE / "data" / "tmp"

CUTOFF = "2026-11-01 00:00:00"          # end of batch 0 (exclusive) in source time (updated_at)
BATCH1_END = "2026-12-01 00:00:00"      # end of batch 1
HISTORY_START = "2021-01-01 00:00:00"

# country, name, region, hemisphere, price index
MARKETS = [
    ("ES", "Spain", "Europe", "Northern", 1.00), ("PT", "Portugal", "Europe", "Northern", 0.95),
    ("FR", "France", "Europe", "Northern", 1.05), ("GB", "United Kingdom", "Europe", "Northern", 1.10),
    ("US", "United States", "North America", "Northern", 1.10), ("MX", "Mexico", "Latin America", "Northern", 0.85),
    ("BR", "Brazil", "Latin America", "Southern", 0.80), ("CL", "Chile", "Latin America", "Southern", 0.90),
    ("PE", "Peru", "Latin America", "Southern", 0.85), ("AU", "Australia", "Asia-Pacific", "Southern", 1.15),
    ("ID", "Indonesia", "Asia-Pacific", "Southern", 0.75), ("JP", "Japan", "Asia-Pacific", "Northern", 1.20),
]
# 20 slots weighted by market size: a customer's country is COUNTRY_SLOTS[hash(customer) % 20]
COUNTRY_SLOTS = ["ES", "ES", "PT", "FR", "FR", "GB", "US", "US", "US", "US",
                 "MX", "BR", "BR", "CL", "PE", "AU", "AU", "AU", "ID", "JP"]

# base SKU, product, line, category, list price (EUR), number of variants (colours/sizes)
PRODUCTS = [
    ("SB-001", "Shortboard Pro 6'0", "Shortboards", "Hardgoods", 690, 60),
    ("SB-002", "Fish 5'8", "Shortboards", "Hardgoods", 650, 60),
    ("SB-003", "Step-Up 6'4", "Shortboards", "Hardgoods", 740, 40),
    ("LB-001", "Longboard Classic 9'2", "Longboards", "Hardgoods", 920, 50),
    ("LB-002", "Noserider 9'6", "Longboards", "Hardgoods", 980, 40),
    ("ST-001", "Softtop 7'0", "Softtops", "Hardgoods", 290, 60),
    ("ST-002", "Softtop 8'0", "Softtops", "Hardgoods", 320, 60),
    ("FL-001", "Thruster Fin Set", "Fins & Leashes", "Hardgoods", 69, 80),
    ("FL-002", "Twin Fin Set", "Fins & Leashes", "Hardgoods", 59, 80),
    ("FL-003", "Comp Leash 6'", "Fins & Leashes", "Hardgoods", 39, 80),
    ("FL-004", "Longboard Leash 9'", "Fins & Leashes", "Hardgoods", 45, 60),
    ("TW-001", "Traction Pad", "Traction & Wax", "Hardgoods", 35, 80),
    ("TW-002", "Surf Wax 4-Pack", "Traction & Wax", "Hardgoods", 12, 60),
    ("WS-001", "Fullsuit 3/2", "Wetsuits", "Softgoods", 260, 120),
    ("WS-002", "Fullsuit 4/3", "Wetsuits", "Softgoods", 310, 120),
    ("WS-003", "Hooded 5/4", "Wetsuits", "Softgoods", 390, 80),
    ("WS-004", "Springsuit 2mm", "Wetsuits", "Softgoods", 150, 100),
    ("BS-001", "Boardshort Classic", "Boardshorts", "Softgoods", 55, 120),
    ("BS-002", "Boardshort Performance", "Boardshorts", "Softgoods", 75, 100),
    ("AP-001", "Logo Tee", "Apparel", "Softgoods", 29, 120),
    ("AP-002", "Hoodie", "Apparel", "Softgoods", 69, 100),
    ("AP-003", "Cap", "Apparel", "Softgoods", 25, 80),
    ("AP-004", "Poncho Towel", "Apparel", "Softgoods", 49, 60),
]
COLOURS = ["Black", "White", "Navy", "Sand", "Ocean", "Coral", "Olive", "Red"]

# channel code, name, group, net price factor
CHANNELS = [("RET", "Retail", "DTC", 1.00), ("ECO", "E-commerce", "DTC", 0.97), ("WHS", "Wholesale", "Sell-in", 0.58)]


def rnd(seed: int, k: int, i: str = "i") -> str:
    """SQL expression: a pseudo-random DOUBLE in [0, 1) that depends only on (row, seed, k)."""
    return f"((hash({i}, {seed}, {k}) % 1000003)::DOUBLE / 1000003)"


def connect() -> duckdb.DuckDBPyConnection:
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB))
    con.execute(f"SET memory_limit='{os.environ.get('DM_MEMORY_LIMIT', '1500MB')}'")
    con.execute(f"SET threads={int(os.environ.get('DM_THREADS', '4'))}")
    con.execute(f"SET temp_directory='{TMP}'")
    return con


def run(con, label: str, sql: str) -> None:
    t = time.perf_counter()
    con.execute(sql)
    print(f"  {label:<45s} {time.perf_counter() - t:8.1f} s", flush=True)


def sales_select(seed: int, n_cust: int, id_expr: str, ts_expr: str, i_from: str) -> str:
    """SELECT producing sales lines (without updated_at filtering). `i` is the row number used for randomness."""
    slots = "[" + ", ".join(f"'{c}'" for c in COUNTRY_SLOTS) + "]"
    return f"""
    with base as (
        select i,
               {id_expr} as sales_line_id,
               {ts_expr} as sale_ts,
               {rnd(seed, 1)} as r_sku, {rnd(seed, 2)} as r_cust, {rnd(seed, 3)} as r_chan,
               {rnd(seed, 4)} as r_units, {rnd(seed, 5)} as r_disc, {rnd(seed, 6)} as r_disc2,
               {rnd(seed, 7)} as r_lag, {rnd(seed, 8)} as r_late, {rnd(seed, 9)} as r_new, {rnd(seed, 10)} as r_anon
        from {i_from}
    ),
    shaped as (
        select b.*,
               case when r_chan < 0.40 then 'RET' when r_chan < 0.65 then 'ECO' else 'WHS' end as channel_code,
               1 + floor(pow(r_cust, 1.3) * {n_cust})::BIGINT as cust_idx,
               floor(pow(r_sku, 1.7) * (select count(*) from gen_skus))::BIGINT as sku_idx
        from base b
    )
    select s.sales_line_id,
           s.sale_ts,
           case when s.sale_ts >= TIMESTAMP '2026-09-01' and s.r_new < 0.002
                then 'SB-NEW-00' || (1 + s.i % 3) else k.sku end                                   as sku,
           case when s.channel_code = 'RET' and s.r_anon < 0.03 then null
                else 'C' || lpad(s.cust_idx::VARCHAR, 8, '0') end                                  as customer_code,
           s.channel_code,
           case when s.channel_code = 'RET' and s.r_anon < 0.03
                then {slots}[1 + (hash(s.i, {seed}, 11) % 20)::INT]
                else {slots}[1 + (hash(s.cust_idx, {seed}, 99) % 20)::INT] end                     as country_code,
           s.r_units, s.r_disc, s.r_disc2,
           -- source time: normally a few minutes after the sale; 0.05% of lines sync 20-40 days late
           s.sale_ts + to_seconds(case when s.r_late < 0.0005 then 1728000 + (s.r_lag * 1728000)::BIGINT
                                       else 60 + (s.r_lag * 600)::BIGINT end)                      as updated_at
    from shaped s
    join gen_skus k on k.sku_idx = s.sku_idx
    """


def priced(raw_select: str) -> str:
    """Adds units, the price valid on the sale date (SCD2 range lookup) and the amounts."""
    return f"""
    select sales_line_id, sale_ts, sku, customer_code, channel_code, country_code, units,
           unit_price::DECIMAL(10, 2)                                                                     as unit_price,
           round(units * unit_price, 2)::DECIMAL(12, 2)                                                   as gross_amount,
           round(units * unit_price * disc_rate, 2)::DECIMAL(12, 2)                                       as discount_amount,
           (round(units * unit_price, 2) - round(units * unit_price * disc_rate, 2))::DECIMAL(12, 2)      as sales_amount,
           updated_at
    from (
        select l.*,
               case when l.channel_code = 'WHS' then 4 + floor(l.r_units * 20)::INT
                    else 1 + floor(pow(l.r_units, 3) * 4)::INT end                         as units,
               round(coalesce(v.list_price, 600) * m.price_index * c.price_factor, 2)      as unit_price,
               case when l.r_disc < 0.30 then round(l.r_disc2 * 0.15, 3) else 0 end        as disc_rate
        from ({raw_select}) l
        left join gen_price_versions v
          on v.sku = l.sku and l.sale_ts >= v.effective_from and l.sale_ts < v.effective_to
        join gen_markets m on m.country_code = l.country_code
        join gen_channels c on c.channel_code = l.channel_code
    )
    """


def with_duplicates(seed: int, priced_sql: str, where: str) -> str:
    """Keeps the rows matching `where` and sends ~0.02% of them twice (exact duplicates), in a single pass."""
    return f"""
    select * exclude (copy_n) from (
        select p.*, unnest(case when hash(p.sales_line_id, {seed}, 40) % 5000 = 0 then [1, 2] else [1] end) as copy_n
        from ({priced_sql}) p
        where {where}
    )
    """


def create_helpers(con, seed: int) -> None:
    """Small helper tables (schema gen) used to generate the sources; kept so batch1 can reuse them."""
    con.execute("create schema if not exists gen; create schema if not exists raw")
    con.execute("create or replace table gen.markets (country_code VARCHAR, country_name VARCHAR, region VARCHAR, hemisphere VARCHAR, price_index DOUBLE)")
    con.executemany("insert into gen.markets values (?, ?, ?, ?, ?)", MARKETS)
    con.execute("create or replace table gen.channels (channel_code VARCHAR, channel_name VARCHAR, channel_group VARCHAR, price_factor DOUBLE)")
    con.executemany("insert into gen.channels values (?, ?, ?, ?)", CHANNELS)
    con.execute("create or replace table gen.base_products (base_sku VARCHAR, product_name VARCHAR, product_line VARCHAR, category VARCHAR, list_price DOUBLE, n_variants INT)")
    con.executemany("insert into gen.base_products values (?, ?, ?, ?, ?, ?)", PRODUCTS)
    colours = "[" + ", ".join(f"'{c}'" for c in COLOURS) + "]"
    # one row per SKU, with its starting price; sku_idx orders SKUs by popularity (the generator skews towards low idx)
    con.execute(f"""
        create or replace table gen.skus as
        with v as (
            select *, base_sku || '-' || lpad(variant::VARCHAR, 3, '0') as sku
            from (select b.*, unnest(range(1, b.n_variants + 1)) as variant from gen.base_products b)
        )
        select sku, base_sku,
               product_name || ' - ' || {colours}[1 + variant % 8] || ' #' || (1 + variant // 8) as product_name,
               product_line, category,
               round(list_price * (0.9 + 0.2 * {rnd(seed, 20, 'sku')}), 2) as start_price,
               (row_number() over (order by hash(sku, {seed}, 21)) - 1)::BIGINT as sku_idx
        from v
    """)
    # SCD2 history of product attributes: initial version (2020-01-01), random yearly price increases and the
    # Softtops -> "Beginner Boards" line reorganisation on 2024-01-01
    con.execute(f"""
        create or replace table gen.product_versions as
        with years as (
            select s.*, y.year,
                   (make_date(y.year::INT, 1, 1) + to_days((({rnd(seed, 22, 's.sku, y.year')}) * 60)::INT)) as change_date,
                   {rnd(seed, 23, 's.sku, y.year')} as r_change,
                   1.02 + 0.06 * {rnd(seed, 24, 's.sku, y.year')} as factor
            from gen.skus s, range(2022, 2027) y(year)
        ),
        changes as (
            select sku, DATE '2020-01-01' as effective_from, 1.0 as factor from gen.skus
            union all
            select sku, change_date, factor from years where r_change < 0.5
            union all
            select sku, DATE '2024-01-01', 1.0 from gen.skus where base_sku like 'ST-%'
        ),
        cumulated as (
            select c.sku, c.effective_from,
                   exp(sum(ln(c.factor)) over (partition by c.sku order by c.effective_from rows unbounded preceding)) as cum
            from changes c
        )
        select s.sku, s.product_name,
               case when s.product_line = 'Softtops' and c.effective_from >= DATE '2024-01-01'
                    then 'Beginner Boards' else s.product_line end as product_line,
               s.category,
               round(s.start_price * c.cum, 2)::DECIMAL(10, 2) as list_price,
               c.effective_from::DATE as effective_from,
               -- versions are announced in the source system 15 days before they take effect
               greatest(c.effective_from - INTERVAL 15 DAY, TIMESTAMP '2020-12-01 09:00:00') + INTERVAL 9 HOUR as updated_at
        from cumulated c join gen.skus s using (sku)
    """)
    refresh_price_lookup(con)


def refresh_price_lookup(con) -> None:
    con.execute("""
        create or replace table gen.price_versions as
        select sku, effective_from::TIMESTAMP as effective_from,
               coalesce(lead(effective_from) over (partition by sku order by effective_from), DATE '9999-12-31')::TIMESTAMP as effective_to,
               list_price::DOUBLE as list_price
        from (select * from gen.product_versions qualify row_number() over (partition by sku, effective_from order by updated_at desc) = 1)
    """)


def aliases(con) -> None:
    for t in ["skus", "price_versions", "markets", "channels"]:
        con.execute(f"create or replace temp view gen_{t} as select * from gen.{t}")


def init(rows: int, seed: int) -> None:
    if DB.exists():
        raise SystemExit(f"{DB} already exists: delete it first (rm -f {DB}*) to regenerate.")
    n_cust = max(10_000, rows // 500)
    con = connect()
    t0 = time.perf_counter()
    print(f"init: rows={rows:,} customers={n_cust:,} seed={seed}")
    create_helpers(con, seed)
    con.execute("create or replace table gen.params as select ?::BIGINT as rows, ?::BIGINT as n_cust, ?::INT as seed", [rows, n_cust, seed])
    aliases(con)
    con.execute("create table raw.load_log (batch INT, loaded_at TIMESTAMP)")

    run(con, "raw.markets", """
        create table raw.markets as
        select country_code, country_name, region, hemisphere, TIMESTAMP '2020-12-01 09:00:00' as updated_at from gen.markets""")
    run(con, "raw.channels", """
        create table raw.channels as
        select channel_code, channel_name, channel_group, TIMESTAMP '2020-12-01 09:00:00' as updated_at from gen.channels""")
    # late-arriving product: the SB-NEW-00x SKUs are sold from September 2026 but only reach the source in batch 1
    run(con, "raw.product_versions", f"""
        create table raw.product_versions as
        select sku, product_name, product_line, category, list_price, effective_from, updated_at
        from gen.product_versions where updated_at < TIMESTAMP '{CUTOFF}'""")
    slots = "[" + ", ".join(f"'{c}'" for c in COUNTRY_SLOTS) + "]"
    # customers: ~0.5% with a missing segment, ~0.1% duplicated (an older and a newer record) and ~0.1% withheld
    # until batch 1 (late-arriving dimension). The country uses the same formula as the sales generator.
    run(con, "raw.customers", f"""
        create table raw.customers as
        with c as (
            select i as cust_idx, 'C' || lpad(i::VARCHAR, 8, '0') as customer_code,
                   {slots}[1 + (hash(i, {seed}, 99) % 20)::INT] as country_code,
                   {rnd(seed, 30)} as r_seg, {rnd(seed, 31)} as r_dup,
                   TIMESTAMP '{HISTORY_START}' + to_seconds((({rnd(seed, 32)}) * 180000000)::BIGINT) as signup_ts
            from range(1, {n_cust} + 1) t(i)
            where i % 1000 <> 7
        )
        select customer_code, 'Customer ' || cust_idx as customer_name, country_code,
               case when r_seg < 0.005 then null when r_seg < 0.85 then 'Consumer'
                    when r_seg < 0.95 then 'Surf shop' else 'Surf school' end as segment,
               signup_ts::DATE as signup_date, signup_ts as updated_at
        from c
        union all  -- duplicates: an older record with a typo, the newer one above must win
        select customer_code, 'Custmer ' || cust_idx, country_code, 'Consumer', signup_ts::DATE, signup_ts - INTERVAL 1 DAY
        from c where r_dup < 0.001
    """)
    batch0 = sales_select(seed, n_cust, "i + 1",
                          f"TIMESTAMP '{HISTORY_START}' + to_seconds((i * (epoch(TIMESTAMP '{CUTOFF}') - epoch(TIMESTAMP '{HISTORY_START}')) / {rows})::BIGINT)",
                          f"range({rows}) t(i)")
    # batch 0 contains only what the source had before the cutoff (late lines go to batch 1)
    # plus ~0.02% exact duplicates (the same line sent twice)
    run(con, "raw.sales", f"""
        create table raw.sales as
        {with_duplicates(seed, priced(batch0), f"updated_at < TIMESTAMP '{CUTOFF}'")}
    """)
    # budget: monthly, by country x product line x channel (a coarser grain than sales), from actuals with a bias
    run(con, "raw.budget", f"""
        create table raw.budget as
        with actual as (
            select date_trunc('month', s.sale_ts)::DATE as month, s.country_code, v.product_line, s.channel_code,
                   sum(s.sales_amount) as amount
            from raw.sales s
            join (select *, coalesce(lead(effective_from) over (partition by sku order by effective_from), DATE '9999-12-31') as effective_to
                  from gen.product_versions) v
              on v.sku = s.sku and s.sale_ts >= v.effective_from and s.sale_ts < v.effective_to
            group by all
        ),
        with_future as (
            select * from actual
            union all  -- Nov and Dec 2026 have no actuals yet: budget them as the same month of 2025 + 8%
            select month + INTERVAL 1 YEAR, country_code, product_line, channel_code, amount * 1.08 from actual
            where month in (DATE '2025-11-01', DATE '2025-12-01')
        )
        select month, country_code, product_line, channel_code,
               round(amount * (1.0 + 0.10 * ({rnd(seed, 41, 'month, country_code, product_line, channel_code')} - 0.4)), 2)::DECIMAL(14, 2) as budget_amount,
               (month - INTERVAL 2 MONTH)::TIMESTAMP + INTERVAL 10 HOUR as updated_at
        from with_future
    """)
    con.execute("insert into raw.load_log values (0, now())")
    con.execute("checkpoint")
    summary(con)
    print(f"init done in {time.perf_counter() - t0:.1f} s")


def batch1() -> None:
    con = connect()
    if con.execute("select count(*) from raw.load_log where batch = 1").fetchone()[0]:
        raise SystemExit("batch 1 was already applied")
    rows, n_cust, seed = con.execute("select rows, n_cust, seed from gen.params").fetchone()
    aliases(con)
    t0 = time.perf_counter()
    print(f"batch1: base rows={rows:,}")

    # products: late-arriving SKUs, a retroactive new version and an in-place correction of an existing version
    run(con, "products (new SKUs, retroactive change)", f"""
        insert into gen.product_versions
        select 'SB-NEW-00' || n, 'Shortboard Prototype #' || n, 'Shortboards', 'Hardgoods', 600.00, DATE '2026-09-01',
               TIMESTAMP '2026-11-05 09:00:00'
        from range(1, 4) t(n);
        -- RETROACTIVE: on 2026-11-20 the pricing team records that WS-001-001 changed its price on 2025-03-01
        insert into gen.product_versions
        select sku, product_name, product_line, category, (list_price * 0.80)::DECIMAL(10, 2), DATE '2025-03-01',
               TIMESTAMP '2026-11-20 10:00:00'
        from gen.product_versions where sku = 'WS-001-001'
        qualify row_number() over (order by effective_from desc) = 1;
        -- CORRECTION: the initial price of FL-003-001 was wrong (same effective date, a newer updated_at)
        insert into gen.product_versions
        select sku, product_name, product_line, category, list_price + 5, effective_from, TIMESTAMP '2026-11-21 10:00:00'
        from gen.product_versions where sku = 'FL-003-001' and effective_from = DATE '2020-01-01';
        insert into raw.product_versions
        select sku, product_name, product_line, category, list_price, effective_from, updated_at
        from gen.product_versions where updated_at >= TIMESTAMP '{CUTOFF}';
    """)
    refresh_price_lookup(con)
    slots = "[" + ", ".join(f"'{c}'" for c in COUNTRY_SLOTS) + "]"
    run(con, "customers (late-arriving, type 1 changes)", f"""
        insert into raw.customers
        select 'C' || lpad(i::VARCHAR, 8, '0'), 'Customer ' || i, {slots}[1 + (hash(i, {seed}, 99) % 20)::INT],
               'Consumer', DATE '2026-10-15', TIMESTAMP '2026-11-10 08:00:00' + to_seconds(i % 3600)
        from range(1, {n_cust} + 1) t(i) where i % 1000 = 7;
        -- type 1 change: 0.1% of existing customers become surf schools
        insert into raw.customers
        select customer_code, customer_name, country_code, 'Surf school', signup_date, TIMESTAMP '2026-11-12 08:00:00'
        from raw.customers where updated_at < TIMESTAMP '{CUTOFF}' and hash(customer_code, {seed}, 50) % 1000 = 0
        qualify row_number() over (partition by customer_code order by updated_at desc) = 1;
    """)
    run(con, "channels (type 1 rename)", """
        insert into raw.channels values ('ECO', 'Online store', 'DTC', TIMESTAMP '2026-11-03 09:00:00')""")

    # LATE COMMIT (lookback demo): the source commits a line whose updated_at is 30 minutes OLDER than the newest
    # updated_at that batch 0 contained (= the high watermark the first dbt run reached). A plain
    # "updated_at > watermark" incremental filter would never see it; the 1-hour lookback does.
    run(con, "sales: one late-committed line (lookback demo)", f"""
        insert into raw.sales
        with h as (select max(updated_at) as h0 from raw.sales)
        select 900000000001, h0 - INTERVAL 40 MINUTE, 'AP-001-001', 'C00000001', 'ECO',
               {slots}[1 + (hash(1, {seed}, 99) % 20)::INT],
               1, 29.00, 29.00, 0.00, 29.00, h0 - INTERVAL 30 MINUTE
        from h
    """)
    n1 = max(1, rows * 30 // 2130)  # November has ~30 of the ~2130 days of history
    nov = sales_select(seed, n_cust, "i + 1",
                       f"TIMESTAMP '{CUTOFF}' + to_seconds(((i - {rows}) * (30 * 86400) / {n1})::BIGINT)",
                       f"(select {rows} + j as i from range({n1}) t(j))")
    # only lines sold after ~2026-09-20 can sync after the cutoff (the maximum lag is 40 days)
    con2 = con.execute(f"select epoch(TIMESTAMP '{CUTOFF}') - epoch(TIMESTAMP '{HISTORY_START}'), "
                       f"epoch(TIMESTAMP '2026-09-20') - epoch(TIMESTAMP '{HISTORY_START}')").fetchone()
    i_min = int(rows * con2[1] / con2[0])
    hist = sales_select(seed, n_cust, "i + 1",
                        f"TIMESTAMP '{HISTORY_START}' + to_seconds((i * (epoch(TIMESTAMP '{CUTOFF}') - epoch(TIMESTAMP '{HISTORY_START}')) / {rows})::BIGINT)",
                        f"range({i_min}, {rows}) t(i)")
    run(con, "sales: November lines (+ duplicates)", f"""
        insert into raw.sales
        {with_duplicates(seed, priced(nov), f"updated_at < TIMESTAMP '{BATCH1_END}'")}
    """)
    run(con, "sales: late-arriving October lines", f"""
        insert into raw.sales
        with p as ({priced(hist)})
        select * from p where updated_at >= TIMESTAMP '{CUTOFF}' and updated_at < TIMESTAMP '{BATCH1_END}'
    """)
    # corrections: 0.01% of the historical lines are re-sent with one more unit (they may be years old)
    run(con, "sales: corrections of old lines", f"""
        insert into raw.sales
        select sales_line_id, sale_ts, sku, customer_code, channel_code, country_code,
               units + 1, unit_price, ((units + 1) * unit_price)::DECIMAL(12, 2), discount_amount,
               ((units + 1) * unit_price - discount_amount)::DECIMAL(12, 2),
               TIMESTAMP '2026-11-25 03:00:00' + to_seconds(sales_line_id % 3600)
        from raw.sales
        where updated_at < TIMESTAMP '{CUTOFF}' and hash(sales_line_id, {seed}, 51) % 10000 = 0
        qualify row_number() over (partition by sales_line_id order by updated_at desc) = 1
    """)
    run(con, "budget: December reforecast", """
        insert into raw.budget
        select month, country_code, product_line, channel_code, (budget_amount * 1.05)::DECIMAL(14, 2),
               TIMESTAMP '2026-11-28 10:00:00'
        from raw.budget where month = DATE '2026-12-01'
    """)
    con.execute("insert into raw.load_log values (1, now())")
    con.execute("checkpoint")
    summary(con)
    print(f"batch1 done in {time.perf_counter() - t0:.1f} s")


def summary(con) -> None:
    for (t,) in con.execute("select table_name from information_schema.tables where table_schema = 'raw' order by 1").fetchall():
        n = con.execute(f"select count(*) from raw.{t}").fetchone()[0]
        print(f"  raw.{t:<20s} {n:>15,} rows")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["init", "batch1"])
    ap.add_argument("--rows", type=int, default=5_000_000, help="sales lines in batch 0 (default 5,000,000)")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    init(a.rows, a.seed) if a.step == "init" else batch1()
