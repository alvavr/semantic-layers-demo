# A complete dimensional model with dbt: a star schema with 500 million rows

A Kimball star schema on the Swell Co. sales (the fictional surf brand of this repository), built with dbt Core +
DuckDB on a mini PC, scaled up to **500 million sales lines**. It is not a toy: it reproduces the problems that make
dimensional models hard in real life (late data, retroactive changes, duplicates, keys that must never change) and
shows how to solve and **test** each one in dbt. It also measures the trade-off between Kimball's integer surrogate
keys and the hash keys that are the usual default in dbt projects.

> Spanish version: [README_ES.md](README_ES.md). Exact commands, timings and sizes: [RESULTS.md](RESULTS.md).

```
raw (source system, scripts/generate.py)          staging (views)          marts
  markets, channels, customers,          →   dedup, null handling   →   dim_date            (static, generated)
  product_versions (effective dates),                                    dim_market          (type 1)
  sales (500M lines), budget                                             dim_channel         (type 1)
  every table has updated_at                                             dim_customer        (type 1 + inferred members)
                                                                         dim_product         (SCD type 2)
                                                                         dim_product_line    (shrunken rollup)
                                                                         fct_sales           (line grain, 500M rows)
                                                                         fct_budget          (month x market x line x channel)
```

## The star schema

| Table | Type | Surrogate key | Natural key | Notes |
|---|---|---|---|---|
| `dim_date` | static, generated with `generate_series` | `date_id` = yyyymmdd | `date` | 2020-2027 + unknown member |
| `dim_market` | type 1 | `market_id` | `country_code` | country → region, hemisphere |
| `dim_channel` | type 1 | `channel_id` | `channel_code` | Retail, E-commerce, Wholesale |
| `dim_customer` | type 1 + inferred members | `customer_id` | `customer_code` | 1M customers at full scale; -2 = anonymous sale |
| `dim_product` | **SCD type 2** | `product_id` (one per version) | `sku` (+ `valid_from` per version) | ~1,800 SKUs, ~6,500 versions: price changes, a product line reorganisation |
| `dim_product_line` | shrunken rollup of `dim_product` | `product_line_id` | `product_line` | the grain of the budget |
| `fct_sales` | transaction fact, incremental | `sales_line_id` (degenerate) | | 5 integer keys + 4 additive measures |
| `fct_budget` | periodic fact at a coarser grain | (date, market, line, channel) | | drill-across with `fct_sales` through conformed attributes |

The fact table stores **only integer surrogate keys and additive numeric measures** (`units`, `gross_amount`,
`discount_amount`, `sales_amount`). Two exceptions, on purpose: `sales_line_id` (a degenerate dimension: the line
number of the source, needed as the merge key of the incremental load) and two audit columns, `source_updated_at`
(the incremental watermark) and `_loaded_at` (the dbt run that wrote the row). The benchmark below measures the fact
without them too.

Every dimension has an **unknown member** with key `-1` (and `dim_customer` a "not applicable" member `-2` for
anonymous sales). A fact whose natural key doesn't match is loaded with `-1` instead of being dropped (inner join) or
left null (it would disappear from BI filters and break the totals). A test checks that every dimension has exactly
one unknown member.

## Design decisions

### 1. Integer surrogate keys that never change

Kimball's rule is that a fact references dimensions through meaningless integer keys. dbt projects usually do
something else: `dbt_utils.generate_surrogate_key()`, an MD5 hash of the natural key, stored as a 32-character
string. Hashes are convenient: they are computed from the row itself, with no state and no lookup, so a dbt model
stays a pure `select`. Integers need **state** (which ids already exist?), and dbt is built around stateless models.

This project shows how to get Kimball keys in dbt anyway: every dimension is an **incremental** model that

1. reads only the source rows changed since the last run (`updated_at > max(source_updated_at)` in `{{ this }}`);
2. looks up the key that each natural key already has in `{{ this }}` and keeps it;
3. gives new natural keys `max(existing key) + row_number()`, ordered by the natural key (deterministic);
4. writes only those rows (`delete+insert` on the surrogate key).

So an id, once assigned, never changes, and the fact can safely store it. The macro is in
[macros/keys.sql](macros/keys.sql):

```sql
{{ stable_key('customer_id', 'e.customer_id', 'c.customer_code') }}
-- coalesce(e.customer_id,
--          (select coalesce(max(customer_id), 0) from {{ this }})
--          + row_number() over (partition by e.customer_id is null order by c.customer_code))::INTEGER
```

The price of the state: **a dimension can never be rebuilt from scratch** without rebuilding the facts, because the
ids could be assigned differently. The dimensions therefore have `full_refresh: false`: `dbt build --full-refresh`
leaves them alone (to rebuild everything, delete the DuckDB file). This is the real Kimball trade-off: the key
assignment is part of the warehouse's history, like a sequence in a database.

Why bother? Because the key is stored in the biggest table, once per row. See the benchmark: on 500M rows the
integer keys are several times smaller than the hashes and joins are faster. And because an integer key can point to
an **SCD2 version**, to an **inferred member** or to the **unknown member**, which a hash of the natural key cannot do
without the same lookups.

`dim_date` is the accepted exception: `date_id` is a "smart" integer key (20261130), because dates never change.

### 2. SCD type 2 from business effective dates (and retroactive changes)

The source keeps product attributes in `product_versions`, each with a **business** effective date
(`effective_from`) and the moment it was written (`updated_at`). The usual dbt snapshot builds history from the
moment the snapshot *ran* (load time). That is wrong as soon as a change is recorded late: if on 2026-11-20 the
pricing team records a price that changed on 2025-03-01, a snapshot opens a version on 2026-11-20 and eight months
of sales keep pointing to the wrong price.

`dim_product` builds validity ranges from the business dates instead:

- versions are identified by `(sku, valid_from)`; `valid_to` is the next version's `valid_from` (exclusive), or
  9999-12-31; `is_current` = the open version;
- on each run, the **whole history of every changed SKU** is recomputed (it's tiny) and compared with what's in the
  table; only new versions and versions whose `valid_to` or attributes changed are written, keeping their ids;
- a **retroactive change** (a new version with an effective date in the past) therefore inserts a new row and
  shortens the previous version's `valid_to`; a **correction** (same `effective_from`, a newer `updated_at`) updates
  the version in place, same `product_id`.

The facts must follow: `fct_sales` looks up the product version valid on the **sale date** (a range join
`sale_date >= valid_from and sale_date < valid_to`), and on each incremental run it **re-keys** the existing facts
of the SKUs whose versions were rewritten (it knows them because `dim_product._loaded_at` is newer than the fact's
last load), from the earliest affected date onwards. It does so from the fact itself (fact → old version → SKU →
correct version), without re-reading the 500M-row source.

The demo: WS-001-001 receives, in batch 1, a version effective 2025-03-01 with a 20% lower price. Before batch 1 it
had four versions; after it, five, and the sales between 2025-03-01 and 2026-01-11 moved from version 3 to the new
version (see [RESULTS.md](RESULTS.md)). A singular test,
`assert_sales_point_to_product_version_valid_on_sale_date`, fails if any sale points to a version that wasn't valid
on its date: it is exactly the bug a snapshot-based dimension would introduce silently.

### 3. Incremental loads by timestamp

Every source table has `updated_at`. Every incremental model processes `updated_at > max(updated_at already
loaded)`. The watermark is the **source** timestamp, not the business date, so:

- **late-arriving facts** (a sale of October that reaches the source in November) are picked up, and they get the
  product version valid on their sale date, not today's;
- **corrections** of old lines (the same `sales_line_id` re-sent with a newer `updated_at`, even years later) replace
  the old row (`merge` on `sales_line_id`; `delete+insert` ran out of memory at 500M, see RESULTS.md);
- **duplicates** in the source (the same line sent twice) are removed inside the batch with
  `qualify row_number() over (partition by sales_line_id order by updated_at desc) = 1`. Deduplicating only the batch
  (not the 500M-row source) is what keeps the incremental run cheap; the first build deduplicates the whole source
  with `dedup_latest` ([macros/dedup.sql](macros/dedup.sql)), which only runs the window on the duplicated keys; a reconciliation test
  (`assert_fact_reconciles_with_source`) checks that the fact has every distinct source line exactly once and the
  same total amount.

Limitation, stated honestly: a timestamp watermark assumes that the source writes `updated_at` in commit order. A
row committed late with an older timestamp would be missed. Real pipelines add a safety overlap (`updated_at >
watermark - interval '1 hour'`, harmless with `merge`) or use CDC. Deleted source rows are not handled
either (they'd need soft deletes or CDC).

### 4. Late-arriving dimensions: two patterns

- **Inferred members** (`dim_customer`). A sale can reference a customer whose master record hasn't arrived yet.
  `int_sales_customer_codes` keeps every customer code seen in the sales; `dim_customer` inserts the unseen ones as
  inferred rows (`is_inferred = true`, placeholder attributes) with their definitive `customer_id`. When the real
  record arrives, the same row is overwritten: the facts never need to be touched. A `warn` test keeps inferred
  members visible.
- **Unknown member + retry** (`dim_product`). Sales of three new SKUs (`SB-NEW-00x`) arrive before the products. They
  are loaded with `product_id = -1`, and every incremental run re-reads the source lines of facts that still have a
  `-1` key. When the products arrive (batch 1), those facts get their real key. A `warn` test fails if more than
  0.1% of the sales amount is on the unknown product.

### 5. Budget at a coarser grain

The budget is planned by month, country, **product line** and channel. Its fact can't use `product_id` (it doesn't
exist at that grain), so it uses a **shrunken rollup dimension**, `dim_product_line`, whose attributes are conformed
with `dim_product`. Budget vs actual is a **drill-across**: aggregate each fact to the common grain, then join on the
conformed attributes (example in `scripts/demo_checks.py`). Note the line reorganisation of 2024 (Softtops became
"Beginner Boards"): the budget and the SCD2 product versions agree on it because both use business dates.

### 6. Tests for real-life problems

| Problem | Test |
|---|---|
| Duplicate / missing surrogate keys | `unique` + `not_null` on every `*_id` |
| Duplicate natural keys | `unique` on `customer_code`, `channel_code`...; `unique_combination_of_columns(sku, valid_from)` |
| Nulls in dimension attributes | `not_null` on attributes (staging replaces source nulls with `'Unknown'`) |
| Unknown member missing | generic test `has_unknown_member` on every dimension |
| SCD2: more than one current version | `unique` on `sku` with `where: is_current` |
| SCD2: overlapping ranges or gaps | `dbt_utils.mutually_exclusive_ranges(valid_from, valid_to, partition_by=sku, gaps='not_allowed')` |
| SCD2: inverted ranges | `expression_is_true: valid_from < valid_to` |
| Orphan facts | `relationships` from each fact key to its dimension |
| Facts pointing to the wrong SCD2 version | singular `assert_sales_point_to_product_version_valid_on_sale_date` |
| Lost or duplicated lines | singular `assert_fact_reconciles_with_source` (counts and amounts) |
| Measures that don't add up | `expression_is_true: sales_amount = gross_amount - discount_amount`, `units > 0` |
| Too many unknowns (broken lookup) | singular `assert_unknown_product_share_is_small` (warn) |
| Late customers still inferred | `accepted_values(is_inferred, [false])` (warn) |

A real bug the tests caught while building this: dbt could not infer that `fct_sales` depends on `dim_date`, because
the `ref` only appears in the incremental branch (`{% if is_incremental() %}`); the first incremental run failed until
a `-- depends_on:` hint was added.

## Running it

From the repository root, with [uv](https://docs.astral.sh/uv/):

```bash
cd dimensional-model
export DBT_PROFILES_DIR=.
uv run --group dbt dbt deps
uv run scripts/generate.py init --rows 5000000   # batch 0: history 2021-01 → 2026-10 (≈ 5 s)
uv run --group dbt dbt build                     # star schema: 15 models + 83 tests
uv run scripts/demo_checks.py before             # the records that will change
uv run scripts/generate.py batch1                # batch 1: November 2026, with all the "real life" problems
uv run --group dbt dbt build                     # incremental run
uv run scripts/demo_checks.py                    # evidence of every case
uv run --group dbt scripts/benchmark.py --runs 3 # key-type benchmark (builds the dw_bench schema)
# or everything at once, with timings and peak memory: scripts/run_scale.sh 5000000
```

Everything is written to `data/dimensional.duckdb` (git-ignored). `generate.py` refuses to overwrite it: delete it
to start again. DuckDB is limited to `DM_MEMORY_LIMIT` (default 1500MB) and `DM_THREADS` (default 4) and spills to
`data/tmp`, because the machine also runs other services. `--rows 500000000` needs ~60 GB of disk for the star
schema, and peaked at 95 GiB with the benchmark (see RESULTS.md).

## Results (500M rows on a mini PC with <1 GB for DuckDB)

Full log, with the 5M and 50M runs and every problem found: [RESULTS.md](RESULTS.md).

| | 5M | 50M | 500M |
|---|---:|---:|---:|
| Generate the source (batch 0) | 5 s | 55 s | 9.5 min |
| First `dbt build` (15 models + 83 tests) | 7.5 s | 22 s | 5.6 min |
| Incremental `dbt build` (batch 1, +1.4% rows, all the "real life" cases) | 5.3 s | 16 s | 4.8 min |
| `fct_sales` rows | 5.07M | 50.7M | **507.0M** |
| `fct_sales` size | 102 MiB | 1.0 GiB | 10.0 GiB |

All 98 nodes pass at every scale, on the first and on the incremental run. DuckDB ran with `memory_limit=750MB` and
4 threads, next to a media server and a Minecraft server.

**Surrogate keys on the 507M-row fact** (median of 3 runs):

| key type | fact size | 4 key columns | dbt build | join with product + 1M customers | join with market + channel + date |
|---|---:|---:|---:|---:|---:|
| INTEGER (Kimball) | **7.5 GiB** | **2.6 GiB** | **94 s** | **7.3 s** | **3.8 s** |
| UBIGINT `hash()` | 20.1 GiB | 15.2 GiB | 116 s | 17.3 s | 11.2 s |
| MD5 text (`generate_surrogate_key`) | 15.4 GiB | 10.5 GiB | 177 s | 31.1 s | 4.7 s |

Integer keys are 2-2.7× smaller, join 2.4-4.2× faster with a big dimension, and build faster even though they need a
lookup per key. And the hash versions **silently lose 6.1M rows (1.2%)** in an inner join: anonymous sales have no
customer code, and their hash doesn't exist in the dimension, while the integer version points them to the
"not applicable" member (-2). With 10,000 customers (5M rows) MD5 was almost as small as integers: small tests
flatter hash keys.

What broke on the way to 500M (details in RESULTS.md): deduplicating 500M rows with a window ran out of memory (fixed
with an anti-join trick that is also 4.5× faster), and DuckDB's `DELETE` (used by `delete+insert`) needs memory for
every row group it touches, so corrections spread over six years ran out of memory: `fct_sales` uses `merge` instead.
