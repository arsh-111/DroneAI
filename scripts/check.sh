#!/usr/bin/env bash
# All checks inside the dev containers (same as Linux CI/deploy). Usage: scripts/check.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
C="docker compose -f compose.dev.yaml run --rm --no-deps -T"
echo "== backend: ruff + pytest"
$C api sh -c "uv sync --frozen -q && uv run ruff check . && uv run ruff format --check . && uv run pytest -q"
echo "== frontend: eslint + tsc + vitest + build"
$C web sh -c "npm ci --no-audit --no-fund --silent && npm run lint && npm run typecheck && npx vitest run && npm run build"
echo "== all checks passed"
