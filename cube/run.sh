#!/usr/bin/env bash
# Arranca Cube Core en un contenedor (podman o docker) con DuckDB en memoria, leyendo los Parquet de ../data/parquet.
# API REST en http://localhost:4000/cubejs-api/v1 ; Playground en http://localhost:4000 (modo desarrollo).
set -euo pipefail
cd "$(dirname "$0")"
ENGINE=$(command -v podman || command -v docker)
# Secreto local para firmar los tokens de la API (se genera una vez y no se versiona)
[ -f .env ] || echo "CUBEJS_API_SECRET=$(head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 40)" > .env
"$ENGINE" rm -f swellco-cube >/dev/null 2>&1 || true
"$ENGINE" run -d --name swellco-cube -p 4000:4000 \
  --env-file .env \
  -e CUBEJS_DB_TYPE=duckdb \
  -e CUBEJS_DEV_MODE=true \
  -e CUBEJS_TELEMETRY=false \
  -e CUBEJS_TESSERACT_SQL_PLANNER=true \
  -v "$PWD/model:/cube/conf/model:Z" \
  -v "$PWD/../data/parquet:/data/parquet:ro,Z" \
  docker.io/cubejs/cube:v1.8.37
