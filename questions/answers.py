"""Calcula las respuestas de referencia de questions.yaml con SQL directo sobre la base de datos.

Escribe questions/answers.json, que se usa para corregir las respuestas de cada capa semántica.
Uso: uv run questions/answers.py
"""

import datetime
import decimal
import json
from pathlib import Path

import duckdb
import yaml

HERE = Path(__file__).parent
DB = HERE.parent / "data" / "swellco.duckdb"


def plain(v):
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()
    return v


def main() -> None:
    questions = yaml.safe_load((HERE / "questions.yaml").read_text(encoding="utf-8"))
    con = duckdb.connect(str(DB), read_only=True)
    out = []
    for q in questions:
        entry = {k: q.get(k) for k in ("id", "level", "question", "expected", "follows")}
        if q["gold_sql"]:
            cur = con.execute(q["gold_sql"])
            cols = [d[0] for d in cur.description]
            entry["answer"] = [dict(zip(cols, map(plain, row))) for row in cur.fetchall()]
        else:
            entry["answer"] = None
        out.append(entry)
        shown = entry["answer"] if entry["answer"] is None or len(entry["answer"]) <= 4 else entry["answer"][:4] + ["…"]
        print(f'{q["id"]} {q["level"]} {q["question"][:58]:58s} → {shown}')
    (HERE / "answers.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
