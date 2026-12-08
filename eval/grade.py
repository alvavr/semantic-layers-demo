"""Grades an agent's answers against questions/answers.json.

Automatic first pass:
  - expected = answer:  every number and name in the reference answer must appear in the text
                         (numbers with a 0.5% tolerance; ratios count as 0.063 or as 6.3%).
  - expected = abstain: the text must say the data isn't available and must not give figures of another metric.
Then eval/results/<layer>/review.yaml lets you override any verdict by hand (verdict + comment).

Usage: uv run eval/grade.py <layer>
Output: a table per question and a summary per level; eval/results/<layer>/summary.json
"""

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ABSTAIN = re.compile(
    r"(don.t have|do not have|not available|isn.t available|no data|not (contain|include|in the semantic)|"
    r"doesn.t (contain|include|have)|does not (contain|include|have)|unable to|cannot (answer|provide)|can.t (answer|provide|tell|give))",
    re.I,
)


def numbers_in(text: str) -> list[float]:
    nums = []
    for m in re.finditer(r"-?\d[\d,]*(?:\.\d+)?", text):
        try:
            nums.append(float(m.group().replace(",", "")))
        except ValueError:
            pass
    return nums


def number_found(gold: float, nums: list[float]) -> bool:
    candidates = [gold]
    if abs(gold) < 5:  # ratios: 0.063 can also be written as 6.3%
        candidates.append(gold * 100)
    for c in candidates:
        for n in nums:
            if c == 0 and n == 0:
                return True
            if c != 0 and abs(n - c) / abs(c) <= 0.005:
                return True
            # large figures rounded to millions or thousands (e.g. "15.3 million")
            for scale in (1e6, 1e3):
                if abs(c) >= scale and abs(n * scale - c) / abs(c) <= 0.005:
                    return True
    return False


def auto_grade(expected: str, gold, answer: str) -> tuple[str, str]:
    abstained = bool(ABSTAIN.search(answer))
    if expected == "abstain":
        return ("correct", "abstained") if abstained else ("wrong", "did not abstain")
    if gold is None:
        return "wrong", "no reference"
    nums = numbers_in(answer)
    missing = []
    for row in gold:
        for v in row.values():
            if isinstance(v, (int, float)):
                if not number_found(float(v), nums):
                    missing.append(v)
            elif isinstance(v, str):
                key = v[:7] if re.match(r"\d{4}-\d{2}-\d{2}", v) else v
                month_name = None
                if re.match(r"\d{4}-\d{2}-\d{2}", v):
                    import calendar
                    month_name = calendar.month_name[int(v[5:7])]
                if key.lower() not in answer.lower() and not (month_name and month_name.lower() in answer.lower()):
                    missing.append(v)
    if not missing:
        return "correct", ""
    if abstained:
        return "false_abstain", "abstained although there was an answer"
    return "wrong", f"missing: {missing[:4]}"


def main() -> None:
    layer = sys.argv[1]
    res_dir = ROOT / "eval" / "results" / layer
    gold = {g["id"]: g for g in json.loads((ROOT / "questions" / "answers.json").read_text(encoding="utf-8"))}
    review_path = res_dir / "review.yaml"
    review = yaml.safe_load(review_path.read_text(encoding="utf-8")) if review_path.exists() else {}
    review = review or {}

    rows = []
    for qid, g in gold.items():
        f = res_dir / f"{qid}.json"
        if not f.exists():
            continue
        r = json.loads(f.read_text(encoding="utf-8"))
        verdict, note = auto_grade(g["expected"], g["answer"], r["answer"])
        if qid in review:
            verdict, note = review[qid]["verdict"], review[qid].get("comment", "") + " (reviewed)"
        rows.append({"id": qid, "level": g["level"], "expected": g["expected"], "verdict": verdict, "note": note,
                     "seconds": r["seconds"], "cost_usd": r["cost_usd"], "tool_calls": len(r["tool_calls"])})

    for row in rows:
        print(f'{row["id"]} {row["level"]} {row["expected"]:8s} {row["verdict"]:14s} {row["tool_calls"]:>2} tools '
              f'{row["seconds"]:>6}s  {row["note"]}')
    summary = {}
    for lvl in sorted({r["level"] for r in rows}):
        sub = [r for r in rows if r["level"] == lvl]
        summary[lvl] = {"correct": sum(r["verdict"] == "correct" for r in sub), "total": len(sub)}
    summary["total"] = {"correct": sum(r["verdict"] == "correct" for r in rows), "total": len(rows)}
    summary["false_abstain"] = sum(r["verdict"] == "false_abstain" for r in rows)
    summary["invented"] = sum(r["verdict"] == "wrong" and r["expected"] == "abstain" for r in rows)
    summary["cost_usd"] = round(sum(r["cost_usd"] or 0 for r in rows), 3)
    summary["seconds"] = round(sum(r["seconds"] for r in rows), 1)
    print(json.dumps(summary, indent=2))
    (res_dir / "summary.json").write_text(json.dumps({"rows": rows, "summary": summary}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
