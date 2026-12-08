# dbt tutorial: Swell Co.

A beginner-friendly dbt project on the same synthetic Swell Co. data as the semantic-layer comparison. It's the code
behind the blog post *Introduction to dbt (2/2): a hands-on tutorial*.

```
sources (raw tables in DuckDB, loaded by ../data/generate.py)
  → staging      one view per source table: rename and cast, no business logic
  → intermediate joins and business logic reused by several marts (int_sales_enriched)
  → marts        what people and BI tools query (dim_products, fct_sales, mart_budget_vs_actual)
```

It also shows a seed (`channel_groups.csv`), a macro (`summer_season`), an incremental model (`fct_sales`), generic,
package (`dbt_utils`) and singular tests, a snapshot (`products_snapshot`) and the generated docs.

## Run it

From the repository root, with [uv](https://docs.astral.sh/uv/):

```bash
uv run data/generate.py                      # builds ../data/swellco.duckdb
cd dbt-tutorial
export DBT_PROFILES_DIR=.                    # use the profiles.yml in this folder
uv run --group dbt dbt deps                  # installs dbt_utils
uv run --group dbt dbt build                 # seeds, models, tests and snapshots, in dependency order
uv run --group dbt dbt docs generate         # docs and lineage graph in target/ (serve with: dbt docs serve)
```

Everything is built in the `tutorial` schema of the DuckDB file, without touching the raw tables.
