"""Sube los JSON de data/dashboard/ a la data API (RN26).

El token se lee de ~/.config/data-api/admin-token y nunca se imprime.
Uso:  uv run python dimensional-model/scripts/publish_dashboard.py [vista ...]
"""
import os
import sys
import urllib.request
from pathlib import Path

API = os.environ.get("DATA_API", "https://api.alvavr.workers.dev")
DATA = Path(__file__).resolve().parent.parent / "data" / "dashboard"
TOKEN = (Path.home() / ".config" / "data-api" / "admin-token").read_text().strip()

# Sin argumentos sube todas las vistas; con argumentos, solo las indicadas
for view in sys.argv[1:] or ["kpis", "monthly", "budget", "top-products", "model-stats"]:
    request = urllib.request.Request(
        f"{API}/admin/upload/swellco/{view}",
        data=(DATA / f"{view}.json").read_bytes(),
        method="PUT",
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "dashboard-publish"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        print(view, response.status)
