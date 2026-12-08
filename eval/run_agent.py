"""Hace las 30 preguntas a un agente de Claude Code aislado que solo puede usar una capa semántica.

El agente:
  - corre en eval/sandbox/<capa>/, con eval/prompts/common.md + eval/prompts/<capa>.md como system prompt;
  - solo tiene la herramienta Bash, y solo puede ejecutar el comando de la capa (p. ej. `./mf`);
  - ignora la configuración del usuario (--setting-sources "") y no carga servidores MCP salvo los de la capa;
  - no ve los datos en bruto, el generador ni las respuestas de referencia.
Las preguntas con `follows` continúan la conversación anterior (--resume).

Uso: uv run eval/run_agent.py <capa> [--only q01,q02] [--model sonnet]
Salida: eval/results/<capa>/<id>.json (respuesta, sesión, coste y la traza de herramientas)
"""

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "eval"

LAYERS = {
    # capa: (herramientas permitidas, config MCP opcional)
    "dbt": (["Bash(./mf:*)"], None),
    "cube": (["Bash(./cube:*)"], None),
    # Solo en Windows, con Power BI Desktop abierto: el MCP de Microsoft en modo de solo lectura
    "powerbi": (["mcp__powerbi"], EVAL / "sandbox" / "powerbi" / "mcp.json"),
}


def ask(layer: str, question: str, model: str, resume: str | None) -> dict:
    allowed, mcp = LAYERS[layer]
    prompt = (EVAL / "prompts" / "common.md").read_text(encoding="utf-8") + (EVAL / "prompts" / f"{layer}.md").read_text(encoding="utf-8")
    cmd = [
        shutil.which("claude") or "claude", "-p", question,
        "--model", model,
        "--system-prompt", prompt,
        "--tools", "Bash" if layer != "powerbi" else "",
        "--allowedTools", *allowed,
        "--setting-sources", "",
        "--strict-mcp-config",
        "--output-format", "stream-json", "--verbose",
        "--max-turns", "25",
    ]
    if mcp:
        cmd += ["--mcp-config", str(mcp)]
    if resume:
        cmd += ["--resume", resume]
    start = time.time()
    proc = subprocess.run(cmd, cwd=EVAL / "sandbox" / layer, capture_output=True, text=True, encoding="utf-8",
                          timeout=900)
    events = [json.loads(line) for line in proc.stdout.splitlines() if line.startswith("{")]
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    tools = []
    for e in events:
        if e.get("type") == "assistant":
            for block in e["message"].get("content", []):
                if block.get("type") == "tool_use":
                    tools.append(block.get("input"))
    return {
        "answer": result.get("result", proc.stderr[-2000:]),
        "session_id": result.get("session_id"),
        "cost_usd": result.get("total_cost_usd"),
        "num_turns": result.get("num_turns"),
        "seconds": round(time.time() - start, 1),
        "is_error": result.get("is_error", True),
        "tool_calls": tools,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("layer", choices=LAYERS)
    ap.add_argument("--only", help="ids separados por comas")
    ap.add_argument("--model", default="sonnet")
    args = ap.parse_args()

    questions = yaml.safe_load((ROOT / "questions" / "questions.yaml").read_text(encoding="utf-8"))
    only = set(args.only.split(",")) if args.only else None
    out_dir = EVAL / "results" / args.layer
    out_dir.mkdir(parents=True, exist_ok=True)
    sessions: dict[str, str] = {}

    for q in questions:
        if only and q["id"] not in only:
            continue
        resume = sessions.get(q.get("follows")) if q.get("follows") else None
        if q.get("follows") and not resume:
            # una pregunta de seguimiento sin su conversación previa: se reconstruye la cadena
            prev = json.loads((out_dir / f'{q["follows"]}.json').read_text(encoding="utf-8"))
            resume = prev["session_id"]
        r = ask(args.layer, q["question"], args.model, resume)
        sessions[q["id"]] = r["session_id"]
        r.update({"id": q["id"], "level": q["level"], "question": q["question"], "model": args.model})
        (out_dir / f'{q["id"]}.json').write_text(json.dumps(r, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f'{q["id"]} {r["seconds"]:>6}s  {r["answer"][:110]!r}', flush=True)


if __name__ == "__main__":
    main()
