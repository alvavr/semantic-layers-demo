"""merge vs delete+insert for the incremental run of fct_sales, measured from the same starting point.

  1. generate batch 0 into a separate DuckDB file, `dbt run` (initial load), generate batch 1, snapshot the file;
  2. for each strategy, N times: restore the snapshot, `dbt run --vars '{fct_sales_strategy: ...}'` (the incremental
     run of every model), and record the fct_sales model time (run_results.json), the wall time and the peak RSS
     (/usr/bin/time); after the first run of each strategy, `dbt test --select fct_sales` checks the result;
  3. optionally (--lookback-demo): restore the snapshot and run `dbt build` with watermark_lookback = 0 seconds, to
     show which tests fail when the late-committed line is missed.

Usage (from dimensional-model/): uv run scripts/compare_strategies.py --rows 5000000 --runs 3 [--lookback-demo]
"""

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
DATA = HERE / "data"


def sh(cmd: list[str], env: dict, log) -> tuple[int, str]:
    full = ["/usr/bin/time", "-f", "### wall %e s, peak RSS %M KB", "nice", "-n", "10", *cmd]
    p = subprocess.run(full, cwd=HERE, env=env, capture_output=True, text=True)
    out = p.stdout + p.stderr
    log.write(f"\n$ {' '.join(cmd)}\n{out}")
    log.flush()
    return p.returncode, out


def wall_rss(out: str) -> tuple[float, float]:
    m = re.findall(r"### wall ([\d.]+) s, peak RSS (\d+) KB", out)[-1]
    return float(m[0]), int(m[1]) / 1024 / 1024


def model_time(name: str) -> tuple[float, str]:
    r = json.loads((HERE / "target" / "run_results.json").read_text())["results"]
    x = [x for x in r if x["unique_id"].endswith("." + name)][0]
    return x["execution_time"], x["status"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--strategies", default="merge,delete+insert")
    ap.add_argument("--lookback-demo", action="store_true")
    ap.add_argument("--snapshot", help="reuse this DuckDB file (state right after generate.py batch1) instead of "
                                       "generating and loading batch 0 again; it is not deleted")
    ap.add_argument("--tag", default=os.environ.get("DM_MEMORY_LIMIT", "1500MB"), help="suffix of the output files")
    a = ap.parse_args()

    db = DATA / f"cmp_{a.rows}.duckdb"
    snap = Path(a.snapshot) if a.snapshot else DATA / f"cmp_{a.rows}_batch1.duckdb"
    env = dict(os.environ, DBT_PROFILES_DIR=".", DM_DB=str(db))
    dbt = ["uv", "run", "--group", "dbt", "dbt"]
    log = open(DATA / f"compare_{a.rows}_{a.tag}.log", "w")
    log.write(f"rows={a.rows} DM_MEMORY_LIMIT={env.get('DM_MEMORY_LIMIT', '1500MB')} DM_THREADS={env.get('DM_THREADS', '4')}\n")

    if not a.snapshot:
        for f in (db, snap):
            f.unlink(missing_ok=True)
        for cmd in (["uv", "run", "scripts/generate.py", "init", "--rows", str(a.rows)], [*dbt, "run"],
                    ["uv", "run", "scripts/generate.py", "batch1"]):
            rc, out = sh(cmd, env, log)
            print(cmd[-3:], "rc", rc, *wall_rss(out), flush=True)
            if rc:
                raise SystemExit(out[-3000:])
        shutil.copy(db, snap)

    results = {}
    for strategy in a.strategies.split(","):
        runs = []
        for i in range(a.runs):
            shutil.copy(snap, db)
            rc, out = sh([*dbt, "run", "--vars", f"{{fct_sales_strategy: '{strategy}'}}"], env, log)
            wall, rss = wall_rss(out)
            t, status = model_time("fct_sales")
            err = re.findall(r"(Out of Memory Error[^\n]*)", out)
            runs.append({"fct_sales_s": t, "status": status, "wall_s": wall, "peak_rss_gb": rss, "error": err[0] if err else None})
            print(f"{strategy} run {i + 1}: fct_sales {t:.1f} s ({status}), dbt run wall {wall:.1f} s, peak RSS {rss:.2f} GB", flush=True)
            if i == 0 and rc == 0:
                trc, tout = sh([*dbt, "test", "--select", "fct_sales"], env, log)
                done = re.findall(r"Done\. [^\n]*", tout)
                runs[-1]["tests"] = done[-1] if done else f"rc={trc}"
                print(f"  tests: {runs[-1]['tests']}", flush=True)
        ok = [r for r in runs if r["status"] == "success"]
        results[strategy] = {
            "runs": runs,
            "fct_sales_median_s": statistics.median(r["fct_sales_s"] for r in ok) if ok else None,
            "wall_median_s": statistics.median(r["wall_s"] for r in ok) if ok else None,
            "peak_rss_max_gb": max(r["peak_rss_gb"] for r in runs),
        }

    if a.lookback_demo:
        shutil.copy(snap, db)
        rc, out = sh([*dbt, "build", "--vars", "{watermark_lookback: '0 seconds'}"], env, log)
        fails = re.findall(r"FAIL \d+ (\S+)", out)
        done = re.findall(r"Done\. [^\n]*", out)
        results["lookback_0_seconds"] = {"failed_tests": fails, "summary": done[-1] if done else None}
        print("lookback 0 seconds:", fails, done[-1] if done else "", flush=True)

    results["settings"] = {"rows": a.rows, "memory_limit": env.get("DM_MEMORY_LIMIT", "1500MB"),
                           "threads": env.get("DM_THREADS", "4"), "runs": a.runs}
    (HERE / "results" / f"compare_strategies_{a.rows}_{a.tag}.json").write_text(json.dumps(results, indent=1))
    print("\n| strategy | fct_sales (median) | dbt run wall (median) | peak RSS (max) | runs |")
    print("|---|---:|---:|---:|---|")
    for s, r in results.items():
        if s in ("settings", "lookback_0_seconds"):
            continue
        times = ", ".join(f"{x['fct_sales_s']:.1f}" for x in r["runs"])
        med, wall = r["fct_sales_median_s"], r["wall_median_s"]
        med_s = "failed" if med is None else f"{med:.1f} s"
        wall_s = "" if wall is None else f"{wall:.1f} s"
        print(f"| {s} | {med_s} | {wall_s} | {r['peak_rss_max_gb']:.2f} GB | {times} |")
    db.unlink(missing_ok=True)
    if not a.snapshot:
        snap.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
