#!/usr/bin/env bash
# End-to-end run at one scale, with timings and peak memory: generate batch 0 → dbt build (full) → generate batch 1
# → dbt build (incremental) → demo checks → key benchmark → sizes. Output: data/run_<rows>.log
#
# Usage (from dimensional-model/): scripts/run_scale.sh 5000000 [--no-benchmark]
# Env: DM_MEMORY_LIMIT, DM_THREADS (DuckDB limits), DM_DB (DuckDB file), BENCH_ARGS (e.g. --drop-after),
#      RESUME=1 (keep the generated batch 0, start at the initial dbt build)
set -euo pipefail
cd "$(dirname "$0")/.."
ROWS=${1:?rows}
LOG=data/run_${ROWS}.log
export DM_DB=${DM_DB:-$PWD/data/dimensional.duckdb}
export DBT_PROFILES_DIR=.
mkdir -p data/tmp
exec > >(tee -a "$LOG") 2>&1

step() {  # step <label> <command...>: runs with nice, prints wall time and peak RSS
  local label=$1; shift
  echo; echo "=== $label: $*"; echo "free: $(free -m | awk '/Mem:/{print $7}') MiB available"
  /usr/bin/time -f "### $label: wall %e s, peak RSS %M KB" nice -n 10 "$@"
}
models_time() {  # per-model execution times of the last dbt invocation
  uv run python -c "
import json; r=json.load(open('target/run_results.json'))['results']
for x in sorted(r, key=lambda x: -x['execution_time'])[:12]: print(f\"  {x['execution_time']:8.1f} s  {x['status']:<6} {x['unique_id'].split('.')[-1] if x['unique_id'].startswith('model') else x['unique_id'].split('.')[2]}\")"
}

echo "machine: $(nproc) cores, $(free -g | awk '/Mem:/{print $2}') GB RAM; $(uv run python -c 'import duckdb;print("duckdb", duckdb.__version__)')"
echo "DM_MEMORY_LIMIT=${DM_MEMORY_LIMIT:-1500MB} DM_THREADS=${DM_THREADS:-4}"
if [[ -z "${RESUME:-}" ]]; then  # RESUME=1: keep the generated batch 0 and start at the initial dbt build
  rm -f "$DM_DB" "$DM_DB.wal"
  step "generate batch 0" uv run scripts/generate.py init --rows "$ROWS"
fi
ls -l "$DM_DB"
step "dbt build (initial, full)" uv run --group dbt dbt build
models_time
cp target/run_results.json "data/run_results_${ROWS}_initial.json"
step "demo checks (before batch 1)" uv run scripts/demo_checks.py before
step "generate batch 1" uv run scripts/generate.py batch1
step "dbt build (incremental, batch 1)" uv run --group dbt dbt build
models_time
cp target/run_results.json "data/run_results_${ROWS}_batch1.json"
step "demo checks" uv run scripts/demo_checks.py
if [[ "${2:-}" != "--no-benchmark" ]]; then
  step "benchmark" uv run --group dbt scripts/benchmark.py --runs 3 ${BENCH_ARGS:-}
fi
echo; echo "=== sizes"
ls -l "$DM_DB"
uv run python -c "
import duckdb; import os; c=duckdb.connect(os.environ['DM_DB'], read_only=True)
for s,t in c.execute(\"select schema_name, table_name from duckdb_tables() order by 1,2\").fetchall():
    n=c.execute(f'select count(distinct block_id) from pragma_storage_info(\'{s}.{t}\') where block_id>=0').fetchone()[0]
    rows=c.execute(f'select count(*) from {s}.{t}').fetchone()[0]
    print(f'  {s+\".\"+t:<35s} {rows:>14,} rows {n*0.25:>10,.1f} MiB')"
