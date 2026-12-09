# Results log

Everything below was run on 2026-12-09 and measured, not estimated. Raw logs are in `data/` (git-ignored); the
benchmark numbers and the per-node dbt timings of the 500M run are committed in [results/](results/).

## Machine and settings

| | |
|---|---|
| Machine | mini PC, AMD Ryzen 7 5800H (8 cores / 16 threads), 15 GB RAM, NVMe SSD (WD SN530 1 TB), Bazzite Linux (kernel 6.17) |
| Shared with | a media server and a Minecraft server (Java, 3.5 GB RSS). **Only ~2.5 GB of RAM were available, and swap was full** |
| Software | DuckDB 2.0.1, dbt Core 1.12.8, dbt-duckdb 1.11.1, dbt_utils 1.4.2, Python 3.12 via uv |
| DuckDB limits | `memory_limit` **750 MB** (700 MB for the 500M benchmark), `threads=4`, `temp_directory=data/tmp`; all heavy commands under `nice -n 10` |
| Safety | a watchdog logged available RAM and disk every 10 s (`data/memwatch.log`) and would have killed only this project's processes below 400 MB of available RAM. It never fired |

The task suggested `memory_limit=3GB`; that would have pushed the other services into an already full swap, so the
limit was lowered (1.5 GB for the 5M smoke test, then 800 MB, then 750 MB). The process RSS is higher than
`memory_limit` (dbt + Python + DuckDB overhead): 1.0-1.4 GB at 500M. Available RAM went below the 1.5 GB guideline
for a few minutes (minimum 1.08 GB during a failed experiment with a 1.2 GB limit, 1.2-1.3 GB during the 500M
benchmark), never below 1 GB.

## Commands

```bash
cd dimensional-model
export DBT_PROFILES_DIR=. DM_MEMORY_LIMIT=750MB DM_THREADS=4
scripts/run_scale.sh 5000000                              # 5M (separate file: DM_DB=$PWD/data/scale_5m.duckdb)
scripts/run_scale.sh 50000000                             # 50M (DM_DB=$PWD/data/scale_50m.duckdb)
BENCH_ARGS=--drop-after scripts/run_scale.sh 500000000    # 500M, data/dimensional.duckdb
```

`run_scale.sh` = generate batch 0 → `dbt build` (full) → demo checks "before" → generate batch 1 → `dbt build`
(incremental) → demo checks → key benchmark (3 runs) → sizes. Each step is timed with `/usr/bin/time` (wall time,
peak RSS). "Rows" below are sales lines; batch 0 is the history 2021-01 → 2026-10, batch 1 is November 2026 (+1.4%).

The 500M run needed three fixes along the way (see [Problems found](#problems-found)); the timings shown for 500M are
from the final code. The 5M and 50M runs were repeated at the end with the final code, so the three scales are
comparable.

## Scaling: 5M → 50M → 500M

| Step | 5M | 50M | 500M |
|---|---:|---:|---:|
| Generate batch 0 (`generate.py init`) | 5.3 s | 55.2 s | 569.6 s (9.5 min) |
| `dbt build`, first run (15 models + 83 tests) | 7.5 s | 22.4 s | 333.0 s (5.6 min) |
| ... of which `fct_sales` | 0.7 s | 9.2 s | 182.2 s |
| ... of which test `assert_fact_reconciles_with_source` | 0.1 s | 2.5 s | 69.2 s |
| ... of which test `unique(fct_sales.sales_line_id)` | 0.1 s | 1.6 s | 56.9 s |
| Generate batch 1 (`generate.py batch1`) | 0.4 s | 2.5 s | 25.1 s |
| `dbt build`, incremental run (batch 1) | 5.3 s | 15.6 s | 289.9 s (4.8 min) |
| ... of which `fct_sales` (MERGE) | 0.5 s | 5.3 s | 126.7 s |
| ... of which test `assert_fact_reconciles_with_source` | 0.1 s | 2.5 s | 73.7 s |
| ... of which test `unique(fct_sales.sales_line_id)` | 0.1 s | 1.7 s | 62.7 s |
| Peak RSS of `dbt build` | 0.59 GB | 1.01 GB | 1.39 GB |
| Key benchmark (3 builds + 3x2 queries per variant) | 40 s | 168 s | 2,070 s (34.5 min) |
| Rows in `raw.sales` after batch 1 | 5,071,851 | 50,718,697 | 507,188,694 |
| Rows in `fct_sales` (= distinct source lines) | 5,070,372 | 50,703,787 | **507,037,770** |
| Customers in `dim_customer` | 10,002 | 100,002 | 1,000,002 |
| Size of `raw.sales` | 133 MiB | 1,491 MiB | 14,891 MiB |
| Size of `fct_sales` | 102 MiB | 1,003 MiB | 10,193 MiB |
| DuckDB file at the end | 0.98 GB | 10.7 GB | 60.5 GB (*) |

(*) At 500M the three benchmark facts were dropped after measuring each one (`--drop-after`), to keep the peak disk
usage below 100 GB: the data directory peaked at **95 GiB** (DuckDB file + spill files) during the benchmark. The
file is 60.5 GB on disk, of which ~55 GB are free blocks that DuckDB reuses but doesn't return to the OS
(`pragma database_size`: 91.8 GiB logical, 227,693 free blocks of 256 KiB).

Extrapolation that was made before running 500M (from 50M, ×10, assuming linear): generation ~9 min, full build
~10 min, ~80 GB of disk with the benchmark. Actual: generation 9.5 min, full build 5.6 min (after the dedup fix),
peak disk 95 GiB. Every step was far below the 2 h limit; the whole 500M pipeline (generate, build, batch 1,
incremental build, checks) takes ~22 minutes, plus 35 minutes of benchmark.

All 98 nodes passed at every scale, on the first and on the incremental run. The only warning is
`accepted_values(dim_customer.is_inferred, [false])` after batch 0, by design: the inferred customers waiting for
their master record (917 at 500M), resolved in batch 1.

## Evidence of the "real life" cases (500M)

From `scripts/demo_checks.py`, before and after the batch 1 incremental run.

**Retroactive SCD2 change.** WS-001-001 receives a version effective 2025-03-01 (price 220.72 instead of 256.09),
recorded on 2026-11-20.

| | product_id | valid_from | valid_to | lines in fct_sales |
|---|---:|---|---|---:|
| before | 5063 | 2025-02-09 | 2026-01-12 | 41,175 |
| after | 5063 | 2025-02-09 | **2025-03-01** | 2,493 |
| after | **6535** (new) | 2025-03-01 | 2026-01-12 | **38,682** |

2,493 + 38,682 = 41,175: every sale from 2025-03-01 to 2026-01-11 was re-keyed to the new version, the rest stayed,
and the other versions (5061, 5062, 5064) kept their ids. The test
`assert_sales_point_to_product_version_valid_on_sale_date` passes on all 507M lines.

**In-place correction.** FL-003-001's first version (2020-01-01) got a corrected price (42.29 → 47.29): same
`product_id` 2628, new `_loaded_at`; the other versions untouched.

**Late-arriving product.** Before batch 1, 28,608 lines (64.1M EUR) of SB-NEW-001..003 were on `product_id = -1`.
After batch 1 the three products exist and those lines (plus November's) point to them: 14,337 + 14,206 + 14,187
lines; 0 lines left on the unknown product.

**Inferred customers.** 917 inferred members after batch 0 (customers that had sales but no master record); 0 after
batch 1, with the same `customer_id` (no fact touched).

**Duplicates and corrections.** 150,924 `sales_line_id` appear twice in the source (exact duplicates and corrections);
`fct_sales` has exactly the 507,037,770 distinct lines and the same total amount as the newest version of each line
(test `assert_fact_reconciles_with_source`).

**Late-arriving facts.** 3,608 lines sold between 2026-09-22 and 2026-10-31 reached the source in November; they were
loaded by the incremental run (watermark on `updated_at`, not on the sale date).

**Special members.** 6,085,139 anonymous sales (1.2%) on `customer_id = -2`; 0 on -1.

**Type 1 change.** Channel ECO renamed "E-commerce" → "Online store", same `channel_id` 1.

**Drill-across.** Budget vs actual by product line, 2026 (Jan-Nov): attainment 0.983-0.989 for every line.

## Surrogate key benchmark

Three versions of the same fact (507M rows, the same `sales_line_id`, `date_id` and 4 measures), differing only in
the four dimension keys (product, customer, channel, market), built from the same deduplicated source
(`bench_sales_src`). Q1 joins the fact to the SCD2 product dimension and the 1M-row customer dimension; Q2 to
market, channel and date. Times are the **median of 3 runs** (`scripts/benchmark.py`); sizes are allocated 256 KiB
blocks from `pragma_storage_info`.

### 500M rows (507,037,770)

| key type | fact size | 4 key columns | bytes/row | dbt build (median) | Q1 product + customer | Q2 market + channel + date | rows matched by Q1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| INTEGER (sequential, Kimball) | **7,691 MiB** | **2,676 MiB** | **15.9** | **93.9 s** | **7.31 s** | **3.83 s** | **507,037,770** |
| UBIGINT `hash()` | 20,579 MiB (2.7×) | 15,561 MiB (5.8×) | 42.6 | 116.2 s (1.24×) | 17.25 s (2.4×) | 11.16 s (2.9×) | 500,952,631 |
| MD5 `VARCHAR(32)` (`generate_surrogate_key`) | 15,740 MiB (2.0×) | 10,723 MiB (4.0×) | 32.6 | 176.7 s (1.9×) | 31.06 s (4.2×) | 4.72 s (1.2×) | 500,952,631 |

Individual runs: build int 92.9 / 93.9 / 94.4 s, h64 114.5 / 116.2 / 116.9 s, md5 177.3 / 175.3 / 176.7 s;
Q1 int 7.49 / 7.30 / 7.31 s, h64 17.26 / 17.25 / 17.21 s, md5 30.92 / 31.06 / 31.31 s.

### 50M and 5M rows

| rows | key type | fact size | bytes/row | dbt build | Q1 | Q2 |
|---|---|---:|---:|---:|---:|---:|
| 50.7M | INTEGER | 752 MiB | 15.6 | 5.8 s | 0.36 s | 0.30 s |
| 50.7M | UBIGINT hash | 2,061 MiB | 42.6 | 5.6 s | 1.16 s | 0.85 s |
| 50.7M | MD5 text | 1,578 MiB | 32.6 | 15.0 s | 2.36 s | 0.38 s |
| 5.07M | INTEGER | 76 MiB | 15.7 | 0.6 s | 0.03 s | 0.03 s |
| 5.07M | UBIGINT hash | 206 MiB | 42.7 | 0.6 s | 0.06 s | 0.06 s |
| 5.07M | MD5 text | 97 MiB | 20.0 | 1.3 s | 0.07 s | 0.04 s |

### Reading the benchmark

- **Storage.** Sequential integers compress very well (bit-packing: 4 keys in ~5.5 bytes per row). A 64-bit hash is
  random by construction and doesn't compress at all (exactly 8 bytes × 4 keys = 32 bytes/row). MD5 strings compress
  better than expected (dictionary/FSST: channel and market have 3-12 distinct values per row group), but the
  customer key, with 1M distinct values, doesn't; at 5M rows (10,000 customers) MD5 was almost as small as integers,
  at 500M (1M customers) it is 4× bigger on the key columns. **Small-scale tests flatter hash keys.**
- **Joins.** Joining on a 4-byte integer is 2.4× faster than on a 64-bit hash and 4.2× faster than on a 32-character
  string when the dimension is big (Q1, 1M customers). With tiny dimensions (Q2) MD5 is close to integers (its
  low-cardinality key columns compress to dictionaries), while the random 64-bit hash is the slowest, probably
  because it has to read 2.7× more data (not profiled further).
- **Build.** The hash variants skip three lookups (customer, channel and market keys are computed from the natural
  key), and still are not faster: computing an MD5 per key and row costs more than the hash joins with small
  dimensions. The 64-bit hash variant is 24% slower, MD5 88% slower.
- **Silent data loss.** The hash variants match **6,085,139 fewer rows** in Q1 (1.2% of the sales): the anonymous
  sales have a null `customer_code`, `generate_surrogate_key` turns the null into a hash that doesn't exist in the
  dimension, and an inner join drops them. The integer version stores `-2` (not applicable), which exists in the
  dimension. The same happens to any fact that arrives before its dimension row. Hash keys can't point to an unknown
  or inferred member without doing the same lookup as an integer key.
- **Stability.** DuckDB does not guarantee that `hash()` returns the same values in future versions: persisting it
  as a key is risky (BigQuery's `FARM_FINGERPRINT` or an explicit xxhash64 would be the stable equivalent). MD5 is stable but 32 bytes of text.

## Problems found

1. **dbt could not infer a dependency** (`fct_sales` → `dim_date`): the `ref` only appears inside
   `{% if is_incremental() %}`. The first build would have run the fact before the date dimension; the first
   incremental run failed with a compilation error. Fixed with a `-- depends_on:` hint.
2. **dbt-duckdb re-applies `settings` on every cursor**, and DuckDB refuses to change `temp_directory` once it has
   spilled (`Cannot switch temporary directory after the current one has been used`): the 50M build failed as soon as
   DuckDB started to spill. Fixed by moving the limits to `config_options` (applied once, when the database is opened).
3. **Out of memory deduplicating 500M rows.** `qualify row_number() over (partition by sales_line_id ...)` over the
   whole source failed at 750 MB (`failed to allocate data of size 512.0 MiB`). Fixed with the `dedup_latest` macro:
   find the duplicated keys with a hash aggregate on the key alone, let the other rows pass with an anti join, and run
   the window only on the duplicated ones. It is also faster: the first build of `fct_sales` at 50M went from 41.9 s
   to 9.2 s.
4. **Out of memory in the incremental DELETE.** With `delete+insert`, the incremental run at 500M failed in the
   `DELETE` (`failed to pin block of size 256.0 KiB`), even with a 1.2 GB limit and 2 threads. Experiments on the
   500M fact with 750 MB: deleting 10,000 rows spread over the table failed (even with 1 thread), 1,000 spread rows
   (988 row groups) or 100,000 rows concentrated in the last days (2 row groups) worked. DuckDB's delete cost grows
   with the number of row groups touched, and corrections of old lines touch all ~4,100 of them. An `UPDATE` of the
   same rows worked with 750 MB, and so did a `MERGE` of 100k updates + 100k inserts (16.6 s). Fixed by switching
   `fct_sales` to `incremental_strategy='merge'`. Trade-offs: at 50M the incremental model went from 1.5 s
   (delete+insert) to 5.3 s (merge), and updated row groups are rewritten less compactly (the `units` column grew
   from 340 to 725 MiB after batch 1).
5. **Audit columns are not free**: in the 500M `fct_sales`, `source_updated_at` takes 2,824 MiB, the biggest column
   of the table (28%), because a timestamp per row doesn't compress like the keys. The benchmark fact without audit
   columns is 7.7 GB vs 10.2 GB.
6. **`sales_line_id` doesn't compress** (971 MiB for 507M sequential ids): the dedup's hash join outputs rows out of
   order, so bit-packing sees ~17 random bits per value. An `order by` on the first build would fix it, at the cost of
   sorting 500M rows with <1 GB of RAM (not tried).
7. **Disk peak**: DuckDB doesn't give space back. While building `bench_sales_src` (a 12 GB table) the data directory (DuckDB
   file + spill files) grew from ~30 to ~80 GB; the peak was 95 GiB. Measuring the benchmark variants one at a time and dropping them was
   necessary to stay under 100 GB.
