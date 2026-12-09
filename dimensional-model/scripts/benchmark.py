"""Surrogate key benchmark: INTEGER vs 64-bit hash (UBIGINT) vs MD5 text keys on the sales fact.

Measures, for each variant of the fact (models/benchmark):
  1. dbt model build time (run --runs times, median), from target/run_results.json
  2. storage in DuckDB (allocated 256 KiB blocks per table and per key column, from pragma_storage_info)
  3. query time of two fact→dimension aggregate queries (run --runs times, median)

Usage (from dimensional-model/, after `dbt build` of the star schema):
  uv run --group dbt scripts/benchmark.py --runs 3
  uv run --group dbt scripts/benchmark.py --runs 3 --skip-build     # only storage + queries
"""

import argparse
import json
import os
import statistics
import subprocess
import time
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent.parent
DB = Path(os.environ.get("DM_DB", HERE / "data" / "dimensional.duckdb")).resolve()
FACTS = {"int": "bench_fct_sales_int", "h64": "bench_fct_sales_h64", "md5": "bench_fct_sales_md5"}
KEY_COLS = {
    "int": ["product_id", "customer_id", "channel_id", "market_id"],
    "h64": ["product_h64", "customer_h64", "channel_h64", "market_h64"],
    "md5": ["product_md5", "customer_md5", "channel_md5", "market_md5"],
}


def query_sql(variant: str, q: int) -> str:
    k = {"int": "_id", "h64": "_h64", "md5": "_md5"}[variant]
    f = f"dw_bench.{FACTS[variant]}"
    if q == 1:  # the big join: 1M-row customer dimension + SCD2 product dimension
        return f"""
            select p.category, c.segment, count(*) as n_lines, sum(f.sales_amount) as sales
            from {f} f
            join dw_bench.bench_dim_product p  on p.product{k} = f.product{k}
            join dw_bench.bench_dim_customer c on c.customer{k} = f.customer{k}
            group by all order by all"""
    return f"""
        select m.region, ch.channel_group, d.year, count(*) as n_lines, sum(f.sales_amount) as sales
        from {f} f
        join dw_bench.bench_dim_market m   on m.market{k} = f.market{k}
        join dw_bench.bench_dim_channel ch on ch.channel{k} = f.channel{k}
        join dw.dim_date d                 on d.date_id = f.date_id
        group by all order by all"""


def dbt(*args: str) -> None:
    env = dict(os.environ, DBT_PROFILES_DIR=".")
    cmd = ["nice", "-n", "10", "uv", "run", "--group", "dbt", "dbt", *args]
    print("  $", " ".join(cmd[3:]), flush=True)
    subprocess.run(cmd, cwd=HERE, env=env, check=True, stdout=subprocess.DEVNULL)


def build(v: str, runs: int) -> list:
    times = []
    for i in range(runs):
        dbt("run", "--select", FACTS[v])
        results = json.loads((HERE / "target" / "run_results.json").read_text())["results"]
        times += [r["execution_time"] for r in results if r["unique_id"].endswith("." + FACTS[v])]
        print(f"  build {v} run {i + 1}: {times[-1]:.1f} s", flush=True)
    return times


def connect(read_only=True):
    con = duckdb.connect(str(DB), read_only=read_only)
    con.execute(f"SET memory_limit='{os.environ.get('DM_MEMORY_LIMIT', '1500MB')}'")
    con.execute(f"SET threads={int(os.environ.get('DM_THREADS', '4'))}")
    con.execute(f"SET temp_directory='{HERE / 'data' / 'tmp'}'")
    return con


def blocks(con, table: str, column: str | None = None) -> int:
    where = f"where column_name = '{column}'" if column else ""
    return con.execute(f"""
        select count(distinct b) from (
            select block_id as b from pragma_storage_info('{table}') {where}
            union all
            select unnest(additional_block_ids) from pragma_storage_info('{table}') {where}
        ) where b >= 0""").fetchone()[0]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--drop-after", action="store_true",
                    help="drop each fact variant after measuring it (keeps the peak disk usage low at 500M rows)")
    a = ap.parse_args()

    if not a.skip_build:
        dbt("run", "--selector", "benchmark", "--exclude", *FACTS.values())  # source copy + dims, once
    mib = 262144 / 2**20
    out = {"variants": {}}
    for v, t in FACTS.items():
        build_times = [] if a.skip_build else build(v, a.runs)
        con = connect()
        rows = con.execute(f"select count(*) from dw_bench.{t}").fetchone()[0]
        out["rows"] = rows
        total = blocks(con, f"dw_bench.{t}") * mib
        keys = sum(blocks(con, f"dw_bench.{t}", c) for c in KEY_COLS[v]) * mib
        q = {}
        for qi in (1, 2):
            ts, res = [], None
            for _ in range(a.runs):
                t0 = time.perf_counter()
                res = con.execute(query_sql(v, qi)).fetchall()
                ts.append(time.perf_counter() - t0)
            q[qi] = {"times": ts, "median": statistics.median(ts),
                     "lines": sum(r[-2] for r in res), "sales": float(sum(r[-1] for r in res))}
        con.close()
        out["variants"][v] = {"table_mib": total, "key_columns_mib": keys, "build_times": build_times,
                              "build_median": statistics.median(build_times) if build_times else None,
                              "queries": q}
        print(f"{v}: rows {rows:,}, table {total:,.1f} MiB (4 key columns {keys:,.1f} MiB), build times {build_times}, "
              f"q1 {q[1]['times']}, q2 {q[2]['times']}, q1 lines {q[1]['lines']:,}, q2 lines {q[2]['lines']:,}", flush=True)
        if a.drop_after:
            con = connect(read_only=False)
            con.execute(f"drop table dw_bench.{t}; checkpoint")
            con.close()
            print(f"  dropped dw_bench.{t}", flush=True)
    rows = out["rows"]
    print("\n| key type | fact size (MiB) | 4 key columns (MiB) | bytes/row | dbt build (s, median) | Q1 product+customer (s) | Q2 market+channel+date (s) | rows matched by Q1 |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    names = {"int": "INTEGER (sequential)", "h64": "UBIGINT hash()", "md5": "MD5 VARCHAR(32)"}
    for v, r in out["variants"].items():
        b = r["build_median"]
        print(f"| {names[v]} | {r['table_mib']:,.0f} | {r['key_columns_mib']:,.0f} | {r['table_mib'] * 2**20 / rows:.1f} | "
              f"{'' if b is None else f'{b:.1f}'} | {r['queries'][1]['median']:.2f} | {r['queries'][2]['median']:.2f} | "
              f"{r['queries'][1]['lines']:,} |")
    (HERE / "data" / f"benchmark_{rows}.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
