#!/usr/bin/env bash
# All checks inside the dev containers (same as Linux CI/deploy). Usage: scripts/check.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
# Checks never make billed model calls, whatever .env says.
C="docker compose -f compose.dev.yaml run --rm --no-deps -T -e LLM_SPEND_CAP_USD=0"
echo "== backend: ruff + pytest"
$C api sh -c "uv sync --frozen -q && uv run ruff check . && uv run ruff format --check . && uv run pytest -q"
echo "== frontend: eslint + tsc + vitest + build"
$C web sh -c "npm ci --no-audit --no-fund --silent && npm run lint && npm run typecheck && npx vitest run && npm run build"
echo "== contracts: generated TypeScript DTOs match the API's OpenAPI schema"
$C api sh -c "uv sync --frozen -q && uv run python scripts/export_openapi.py /tmp/openapi.json && tr -d '\r' < frontend/openapi.json | diff -q - /tmp/openapi.json"
$C web sh -c "npx openapi-typescript openapi.json -o /tmp/schema.d.ts >/dev/null && tr -d '\r' < src/lib/api/schema.d.ts | diff -q - /tmp/schema.d.ts"
echo "== all checks passed"
