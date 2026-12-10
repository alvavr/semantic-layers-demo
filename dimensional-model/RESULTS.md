# Results log

Everything below was measured, not estimated. Two sessions:

- **v1 (2026-12-09)**: first version of the model, scaled to 500M rows; key-type benchmark.
- **v2 (2026-12-10)**: the version in this branch. Audit columns removed from the marts (watermarks in
  `meta.etl_watermarks`), 1-hour lookback window, and a fair `merge` vs `delete+insert` comparison at two memory
  levels. All the "Scaling" and "Evidence" numbers below are v2; the key benchmark is from v1 (its three fact
  variants never had audit columns, so it is unaffected).

Raw logs are in `data/` (git-ignored); the comparison results, the benchmark numbers and the per-node dbt timings of
the 500M runs are committed in [results/](results/).

## Machine and settings

| | |
|---|---|
| Machine | mini PC, AMD Ryzen 7 5800H (8 cores / 16 threads), 15 GB RAM, NVMe SSD (WD SN530 1 TB), Bazzite Linux (kernel 6.17) |
| Shared with | a media server and a Minecraft server (Java, 3.5 GB RSS): **only ~2.5 GB of RAM available, swap full**. For the "more memory" comparison of v2, Álvaro stopped both services (~6.9 GB available) |
| Software | DuckDB 2.0.1, dbt Core 1.12.8, dbt-duckdb 1.11.1, dbt_utils 1.4.2, Python 3.12 via uv |
| DuckDB limits | `memory_limit` **750 MB**, `threads=4` (v1 benchmark: 700 MB); "more memory" comparison: **4 GB**, `threads=8`; `temp_directory=data/tmp`; every heavy command under `nice -n 10` |
| Safety | a watchdog logged available RAM and disk every 10 s (`data/memwatch.log`) and would have killed only this project's processes below 400 MB of available RAM. It never fired |

The task suggested `memory_limit=3GB`; with the other services running that would have pushed them into an already
full swap, so the limit was lowered to 750 MB. The process RSS is higher than `memory_limit` (dbt + Python + DuckDB
overhead): 1.0-1.3 GiB at 500M. Available RAM went below the 1.5 GB guideline for a few minutes in v1 (minimum
1.08 GB, during a failed experiment with a 1.2 GB limit), never below 1 GB; in v2 the minimum was 1.6 GB.

## Commands (v2)

```bash
cd dimensional-model
export DBT_PROFILES_DIR=. DM_MEMORY_LIMIT=750MB DM_THREADS=4
DM_DB=$PWD/data/scale_5m.duckdb  scripts/run_scale.sh 5000000  --no-benchmark
DM_DB=$PWD/data/scale_50m.duckdb scripts/run_scale.sh 50000000 --no-benchmark
DM_DB=$PWD/data/dimensional_v2.duckdb scripts/run_500m_strategies.sh 500000000   # also tries delete+insert
uv run scripts/compare_strategies.py --rows 5000000  --runs 3 --lookback-demo       # 750 MB
uv run scripts/compare_strategies.py --rows 50000000 --runs 3                       # 750 MB
export DM_MEMORY_LIMIT=4GB DM_THREADS=8                                              # services stopped
uv run scripts/compare_strategies.py --rows 5000000  --runs 3
uv run scripts/compare_strategies.py --rows 50000000 --runs 3
uv run scripts/compare_strategies.py --rows 500000000 --runs 3 --snapshot $PWD/data/dimensional_v2_batch1_snapshot.duckdb
```

`run_scale.sh` = generate batch 0 → `dbt build` (full) → demo checks "before" → generate batch 1 → `dbt build`
(incremental) → demo checks → sizes (→ key benchmark, without `--no-benchmark`). `run_500m_strategies.sh` is the same
for 500M, but before the normal incremental build it tries `fct_sales` with `delete+insert` at 750 MB and at 1.2 GB.
Each step is timed with `/usr/bin/time` (wall time, peak RSS). "Rows" are sales lines; batch 0 is the history
2021-01 → 2026-10, batch 1 is November 2026 (+1.4%).

## Scaling: 5M → 50M → 500M (v2, 750 MB, 4 threads)

| Step | 5M | 50M | 500M |
|---|---:|---:|---:|
| Generate batch 0 (`generate.py init`) | 5.2 s | 55.3 s | 557.2 s (9.3 min) |
| `dbt build`, first run (15 models + 85 tests) | 7.4 s | 21.5 s | 331.2 s (5.5 min) |
| ... of which `fct_sales` | 0.7 s | 8.6 s | 163.3 s |
| ... of which test `assert_fact_reconciles_with_source` | 0.1 s | 2.2 s | 59.3 s |
| ... of which test `unique(fct_sales.sales_line_id)` | 0.1 s | 1.6 s | 50.5 s |
| Generate batch 1 (`generate.py batch1`) | 0.4 s | 2.7 s | 23.8 s |
| `dbt build`, incremental run (batch 1, merge) | 5.3 s | 14.4 s | 152.0 s (2.5 min) |
| ... of which `fct_sales` | 0.4 s | 2.9 s | 66.8 s |
| ... of which test `assert_fact_reconciles_with_source` | 0.1 s | 3.1 s | 36.4 s |
| ... of which test `unique(fct_sales.sales_line_id)` | 0.1 s | 2.1 s | 23.8 s |
| Peak RSS of `dbt build` | 0.57 GiB | 0.96 GiB | 1.24 GiB |
| Rows in `raw.sales` after batch 1 | 5,071,852 | 50,718,698 | 507,188,695 |
| Rows in `fct_sales` (= distinct source lines) | 5,070,373 | 50,703,788 | **507,037,771** |
| Customers in `dim_customer` | 10,002 | 100,002 | 1,000,002 |
| Size of `raw.sales` | 133 MiB | 1,491 MiB | 14,892 MiB |
| **Size of `fct_sales`** (v2, no audit columns) | **76.5 MiB** | **752.5 MiB** | **7,750 MiB** |
| Size of `fct_sales` in v1 (with `source_updated_at`, `_loaded_at`) | 102 MiB | 1,003 MiB | 10,193 MiB |
| DuckDB file at the end | 0.26 GB | 2.7 GB | 27.0 GB |

Removing the two audit columns made the fact **24-25% smaller** at every scale (500M: 10,193 → 7,750 MiB) and the
incremental `fct_sales` run faster (500M: 126.7 s → 66.8 s, both with merge at 750 MB). Columns of the 500M fact
now (MiB): `sales_amount` 1,715, `gross_amount` 1,700, `customer_id` 1,239, `discount_amount` 1,097, `product_id`
1,032, `sales_line_id` 970, `units` 686, `market_id` 259, `channel_id` 149, `date_id` 2.5
([results/sizes_500000000_v2.txt](results/sizes_500000000_v2.txt)).

All 102 nodes (15 models, 85 tests, 2 on-run-start hooks) passed at every scale, on the first and on the incremental run. The only warning
is `accepted_values(dim_customer.is_inferred, [false])` after batch 0, by design: the inferred customers waiting for
their master record (917 at 500M), resolved in batch 1. The v1 500M file (`data/dimensional.duckdb`, 60.5 GB) is
kept until Álvaro validates; the v2 file is `data/dimensional_v2.duckdb`.

v1, for reference (same machine, 750 MB): the 500M pipeline took ~22 minutes (generation 9.5 min, first build
5.6 min, incremental build 4.8 min) and the key benchmark 35 more; the data directory peaked at 95 GiB during the
benchmark.

## Watermarks without audit columns, and the lookback window (v2)

`meta.etl_watermarks` after the 500M run (rows of `fct_sales`):

| source_name | run | low_watermark | high_watermark |
|---|---|---|---|
| sales | first build | (null) | 2026-10-31 23:59:59 |
| product_versions | first build | (null) | 2026-02-15 09:00:00 |
| sales | batch 1 | 2026-10-31 23:59:59 | 2026-11-30 23:59:59 |
| product_versions | batch 1 | 2026-02-15 09:00:00 | 2026-11-21 10:00:00 |

The two `delete+insert` attempts of the batch 1 run that failed (below) left no row: the hooks run inside the model's
transaction, so the failed runs rolled back their watermark too, and the merge run started from the same window.

**The lookback case.** Line 900000000001 was committed in batch 1 with `updated_at` = 2026-10-31 23:29:59, 30 minutes
*before* the watermark reached by the first load (23:59:59). With the 1-hour lookback the incremental run reads
`updated_at > 22:59:59` and loads it (500M demo check: `missed_without_lookback = true`, `inside_1h_lookback = true`,
`in_fct_sales = true`). The same incremental run at 5M with `--vars '{watermark_lookback: "0 seconds"}'` (from the
same snapshot) fails exactly two tests, `assert_late_committed_rows_loaded` and `assert_fact_reconciles_with_source`
(1 line missing), and passes the other 100 nodes ([results/compare_strategies_5000000_750MB.json](results/compare_strategies_5000000_750MB.json)).

## merge vs delete+insert (incremental run of batch 1)

Same starting point for every run (a copy of the database right after `generate.py batch1`), then the incremental
`dbt run` of all models with `--vars '{fct_sales_strategy: ...}'`. Time = the `fct_sales` model (median of 3 runs
unless stated), peak RSS = the whole `dbt run` process. After the first run of each strategy, `dbt test --select
fct_sales` passed 23/23 for both.

| rows | memory | strategy | `fct_sales` time (median) | runs | `dbt run` wall (median) | peak RSS (max) |
|---|---|---|---:|---|---:|---:|
| 5M | 750 MB, 4 threads | merge | 0.39 s | 0.40, 0.39, 0.39 | 5.6 s | 0.36 GiB |
| 5M | 750 MB, 4 threads | delete+insert | **0.15 s** | 0.15, 0.15, 0.15 | 5.4 s | 0.35 GiB |
| 5M | 4 GB, 8 threads | merge | 0.35 s | 0.35, 0.35, 0.35 | 5.5 s | 0.38 GiB |
| 5M | 4 GB, 8 threads | delete+insert | **0.14 s** | 0.14, 0.14, 0.14 | 5.4 s | 0.37 GiB |
| 50M | 750 MB, 4 threads | merge | 3.16 s | 3.16, 3.15, 3.47 | 8.5 s | 0.93 GiB |
| 50M | 750 MB, 4 threads | delete+insert | **1.50 s** | 1.50, 1.67, 1.47 | 7.0 s | 0.87 GiB |
| 50M | 4 GB, 8 threads | merge | 1.57 s | 1.57, 1.61, 1.57 | 6.9 s | 1.62 GiB |
| 50M | 4 GB, 8 threads | delete+insert | **0.73 s** | 0.72, 0.73, 0.73 | 6.3 s | 1.46 GiB |
| 500M | 750 MB, 4 threads | merge | **66.8 s** (1 run, inside `dbt build`) | 66.8 | | 1.22 GiB |
| 500M | 750 MB, 4 threads | delete+insert | **fails**: out of memory after 19.4 s | | | 1.11 GiB |
| 500M | 1.2 GB, 2 threads | delete+insert | **fails**: out of memory after 30.4 s | | | 1.52 GiB |
| 500M | 4 GB, 8 threads | merge | 41.9 s | 43.7, 41.9, 33.5 | 48.5 s | 4.28 GiB |
| 500M | 4 GB, 8 threads | delete+insert | **12.4 s** | 12.9, 12.4, 12.1 | 19.5 s | 4.22 GiB |

The errors at 500M: `Out of Memory Error: failed to pin block of size 256.0 KiB (715.1 MiB/715.2 MiB used)` and
`(1.1 GiB/1.1 GiB used)`, in the `DELETE` statement. (The 500M "4 GB" runs restore a 27 GB snapshot before each run;
the snapshot copy is not included in the times. A first exploratory pass, 1 run per strategy, gave 43.1 s and 12.1 s.)

**Conclusion (for DuckDB on this machine, nothing more):**

- **Whenever it fits in memory, `delete+insert` is faster**: 2.1-2.6× at 5M and 50M with either memory level, and
  **3.4× at 500M with 4 GB** (12.4 s vs 41.9 s). Peak memory is about the same for both strategies.
- **At 500M with 750 MB (or 1.2 GB), `delete+insert` does not complete** and `merge` does. In DuckDB, a `DELETE`
  needs memory for every row group it touches, and the corrections of batch 1 are spread over six years of history,
  so they touch almost all ~4,100 row groups of the fact; `MERGE` (update in place) doesn't have that cost.
- So the choice depends on the memory available: the default is `merge` (it works with the memory this machine
  normally has free), and `--vars '{fct_sales_strategy: "delete+insert"}'` is the faster option when DuckDB can get
  ~4 GB. How other engines behave (Snowflake, BigQuery...) was not measured here.

## Evidence of the "real life" cases (500M, v2)

From `scripts/demo_checks.py`, before and after the batch 1 incremental run (same values in v1, except the late-committed
line, which only exists in v2).

**Retroactive SCD2 change.** WS-001-001 receives a version effective 2025-03-01 (price 220.72 instead of 256.09),
recorded on 2026-11-20.

| | product_id | valid_from | valid_to | lines in fct_sales |
|---|---:|---|---|---:|
| before | 5063 | 2025-02-09 | 2026-01-12 | 41,175 |
| after | 5063 | 2025-02-09 | **2025-03-01** | 2,493 |
| after | **6535** (new) | 2025-03-01 | 2026-01-12 | **38,682** |

2,493 + 38,682 = 41,175: every sale from 2025-03-01 to 2026-01-11 was re-keyed to the new version, the rest stayed,
and the other versions (5061, 5062, 5064) kept their ids. The test
`assert_sales_point_to_product_version_valid_on_sale_date` passes on all 507M lines. The re-key is driven by the
`product_versions` rows in the fact's watermark window (2026-02-15 09:00 → 2026-11-21 10:00), not by any column of
the dimension.

**In-place correction.** FL-003-001's first version (2020-01-01) got a corrected price (42.29 → 47.29): same
`product_id` 2628; the other versions untouched.

**Late-arriving product.** Before batch 1, 28,608 lines (64.1M EUR) of SB-NEW-001..003 were on `product_id = -1`.
After batch 1 the three products exist and those lines (plus November's) point to them: 14,337 + 14,206 + 14,187
lines; 0 lines left on the unknown product.

**Inferred customers.** 917 inferred members after batch 0 (customers that had sales but no master record); 0 after
batch 1, with the same `customer_id` (no fact touched).

**Duplicates and corrections.** 150,924 `sales_line_id` appear twice in the source (exact duplicates and corrections);
`fct_sales` has exactly the 507,037,771 distinct lines and the same total amount as the newest version of each line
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
4. **Out of memory in the incremental DELETE** (v1). With `delete+insert`, the incremental run at 500M failed in the
   `DELETE` (`failed to pin block of size 256.0 KiB`), even with a 1.2 GB limit and 2 threads. Experiments on the
   500M fact with 750 MB: deleting 10,000 rows spread over the table failed (even with 1 thread), 1,000 spread rows
   (988 row groups) or 100,000 rows concentrated in the last days (2 row groups) worked. DuckDB's delete cost grows
   with the number of row groups touched, and corrections of old lines touch all ~4,100 of them. An `UPDATE` of the
   same rows worked with 750 MB, and so did a `MERGE` of 100k updates + 100k inserts (16.6 s). `fct_sales` therefore
   uses `merge` by default. v2 measured both strategies fairly (section above): with 4 GB `delete+insert` succeeds at
   500M and is 3.4× faster; with 750 MB-1.2 GB it fails again. Merge also rewrites the updated row groups less
   compactly (v1: the `units` column grew from 340 to 725 MiB after batch 1).
5. **Audit columns are not free** (v1): in the 500M `fct_sales`, `source_updated_at` took 2,824 MiB, the biggest
   column of the table (28%), because a timestamp per row doesn't compress like the keys. Fixed in v2: the watermarks
   moved to `meta.etl_watermarks` and the fact went from 10,193 to 7,750 MiB.
6. **`sales_line_id` doesn't compress** (971 MiB for 507M sequential ids): the dedup's hash join outputs rows out of
   order, so bit-packing sees ~17 random bits per value. An `order by` on the first build would fix it, at the cost of
   sorting 500M rows with <1 GB of RAM (not tried).
7. **Disk peak**: DuckDB doesn't give space back. While building `bench_sales_src` (a 12 GB table) the data directory (DuckDB
   file + spill files) grew from ~30 to ~80 GB; the peak was 95 GiB. Measuring the benchmark variants one at a time and dropping them was
   necessary to stay under 100 GB.
8. **dbt dependency inference, again** (v2): the re-key step `ref`s `stg_product_versions` only in the incremental
   branch; the first incremental run failed until it was added to the `-- depends_on:` hint (same as problem 1).
