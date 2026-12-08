#!/usr/bin/env bash
# Starts Cube Core in a container (podman or docker) with in-memory DuckDB, reading the Parquet files in ../data/parquet.
# REST API at http://localhost:4000/cubejs-api/v1 ; Playground at http://localhost:4000 (development mode).
set -euo pipefail
cd "$(dirname "$0")"
ENGINE=$(command -v podman || command -v docker)
# Local secret to sign API tokens (generated once, never committed)
[ -f .env ] || echo "CUBEJS_API_SECRET=$(head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 40)" > .env
"$ENGINE" rm -f swellco-cube >/dev/null 2>&1 || true
"$ENGINE" run -d --name swellco-cube -p 4000:4000 \
  --env-file .env \
  -e CUBEJS_DB_TYPE=duckdb \
  -e CUBEJS_DEV_MODE=true \
  -e CUBEJS_TELEMETRY=false \
  -v "$PWD/model:/cube/conf/model:Z" \
  -v "$PWD/../data/parquet:/data/parquet:ro,Z" \
  docker.io/cubejs/cube:v1.8.37
