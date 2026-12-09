#!/usr/bin/env bash
# The 500M run of RESULTS.md: like run_scale.sh, but the incremental run (batch 1) first tries fct_sales with
# delete+insert (750 MB, then 1.2 GB / 2 threads) and only then runs the default merge.
# A failed model rolls back its transaction, including its row in meta.etl_watermarks, so the next attempt starts from
# the same watermark.
#
# Usage (from dimensional-model/): DM_DB=$PWD/data/dimensional_v2.duckdb scripts/run_500m_strategies.sh 500000000
set -uo pipefail
cd "$(dirname "$0")/.."
ROWS=${1:?rows}
export DBT_PROFILES_DIR=. DM_MEMORY_LIMIT=${DM_MEMORY_LIMIT:-750MB} DM_THREADS=${DM_THREADS:-4}
export DM_DB=${DM_DB:?set DM_DB}
LOG=data/run_${ROWS}_v2.log
mkdir -p data/tmp
exec > >(tee -a "$LOG") 2>&1

step() {
  local label=$1; shift
  echo; echo "=== $label: $*"; echo "free: $(free -m | awk '/Mem:/{print $7}') MiB available; DM_MEMORY_LIMIT=$DM_MEMORY_LIMIT DM_THREADS=$DM_THREADS"
  /usr/bin/time -f "### $label: wall %e s, peak RSS %M KB" nice -n 10 "$@"
}
models_time() {
  uv run python -c "
import json; r=json.load(open('target/run_results.json'))['results']
for x in sorted(r, key=lambda x: -x['execution_time'])[:8]: print(f\"  {x['execution_time']:8.1f} s  {x['status']:<6} {x['unique_id'].split('.')[2]}\")"
}

rm -f "$DM_DB" "$DM_DB.wal"
step "generate batch 0" uv run scripts/generate.py init --rows "$ROWS" || exit 1
step "dbt build (initial, full)" uv run --group dbt dbt build; models_time
cp target/run_results.json "data/run_results_${ROWS}_v2_initial.json"
step "demo checks (before batch 1)" uv run scripts/demo_checks.py before
step "generate batch 1" uv run scripts/generate.py batch1 || exit 1
# snapshot of the state right after batch 1, for scripts/compare_strategies.py --snapshot (more memory)
cp "$DM_DB" "${DM_DB%.duckdb}_batch1_snapshot.duckdb"
step "dbt run (incremental) with fct_sales delete+insert, 750MB" \
  uv run --group dbt dbt run --vars "{fct_sales_strategy: 'delete+insert'}"; models_time
DM_MEMORY_LIMIT=1200MB DM_THREADS=2 step "dbt run fct_sales with delete+insert, 1200MB / 2 threads" \
  uv run --group dbt dbt run --select fct_sales --vars "{fct_sales_strategy: 'delete+insert'}"; models_time
step "dbt build (incremental, merge)" uv run --group dbt dbt build; models_time
cp target/run_results.json "data/run_results_${ROWS}_v2_batch1.json"
step "demo checks" uv run scripts/demo_checks.py
echo; echo "=== sizes"
ls -l "$DM_DB"
uv run python -c "
import duckdb, os; c=duckdb.connect(os.environ['DM_DB'], read_only=True)
for s,t in c.execute(\"select schema_name, table_name from duckdb_tables() where schema_name in ('raw','dw','meta') order by 1,2\").fetchall():
    n=c.execute(f\"select count(distinct block_id) from pragma_storage_info('{s}.{t}') where block_id>=0\").fetchone()[0]
    rows=c.execute(f'select count(*) from {s}.{t}').fetchone()[0]
    print(f'  {s+\".\"+t:<35s} {rows:>14,} rows {n*0.25:>10,.1f} MiB')
print(c.sql(\"select column_name, count(distinct block_id)*0.25 as mib from pragma_storage_info('dw.fct_sales') where segment_type<>'VALIDITY' group by 1 order by 2 desc\"))"
