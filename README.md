# SentinelAI — Docked Drone Security Analyst (prototype)

Stateful, evidence-grounded security analyst over **simulated** drone frame descriptions and telemetry. React/TypeScript console + FastAPI + SQLite, one Docker image. All data is synthetic; this is not certified surveillance or a flight controller.

Status: Phase 4 (operations console) — see `docs/PROGRESS.md`.

## Configuration

Copy `.env.example` to `.env` (git-ignored). All values are read server-side only and are optional: without them the app runs in deterministic (no-LLM) mode, labelled `Deterministic (no LLM): <reason>`.

- Live analyst (default provider Groq): `LLM_PROVIDER=groq`, `GROQ_API_KEY`, `GROQ_MODEL` (`openai/gpt-oss-120b` or `openai/gpt-oss-20b`) and `LLM_SPEND_CAP_USD` > 0. LLM mode is off while the cap is unset or 0. Also set a spend limit in the Groq console.
- `LLM_PROVIDER=anthropic` with `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` is kept as an optional provider but is **unverified** (`docs/DECISIONS.md` D-025).

## Local development (one command)

Requirements: Docker with Compose v2+. Works the same on Windows with Application Control.

```bash
docker compose -f compose.dev.yaml up      # UI http://localhost:5173  (API http://localhost:8010)
scripts/check.sh                            # ruff, pytest, ESLint, tsc, Vitest, build — all in containers
```

Browser smoke (headless Chromium in the Playwright image, against the running dev stack; dev is LLM-off by default):

```bash
docker compose -f compose.dev.yaml --profile e2e run --rm --no-deps e2e
```

Dev uses Groq answers when `.env` sets `LLM_PROVIDER=groq`, `GROQ_API_KEY`, `GROQ_MODEL` and `LLM_SPEND_CAP_USD` > 0; this spends real credit, bounded by the cap. For rule-based answers only (no billed calls), including the e2e run above: prefix the command with `SENTINEL_DEV_LLM_CAP=0`. `scripts/check.sh` always pins the cap to 0.

## Local development without containers

Requirements: uv ≥ 0.11, Python 3.11 (`uv python install 3.11`), Node 24 LTS, npm 11, Docker.

```bash
# backend (standard)
uv sync
uv run uvicorn sentinel.api.main:app --reload --port 8000
uv run pytest && uv run ruff check .

# frontend (standard)
cd frontend && npm ci
npm run dev            # http://localhost:5173, proxies /api -> 127.0.0.1:8000
npm run lint && npm run typecheck && npm test && npm run build
```

### Windows with Application Control (this project's dev machine)

A Windows Application Control policy blocks uv venv launchers and rolldown's native binding (see `docs/DECISIONS.md` D-004/D-005). Equivalent commands that respect the policy:

```bash
PY="$(uv python find 3.11 --no-project)"
uv export --frozen --no-hashes --no-emit-project > "$TEMP/req.txt"
uv pip install --python "$PY" --target .pydeps -r "$TEMP/req.txt"
PYTHONPATH=".pydeps;." "$PY" -m pytest
PYTHONPATH=".pydeps;." "$PY" -m ruff check .
PYTHONPATH=".pydeps;." "$PY" -m uvicorn sentinel.api.main:app --port 8000

# lint + typecheck run natively; vitest / vite build run in a Linux container:
cd frontend && npm ci && npm run lint && npm run typecheck
docker run --rm -v "$PWD:/src:ro" node:24-slim sh -c \
  'mkdir /w && cd /src && tar cf - --exclude=node_modules --exclude=dist . | tar xf - -C /w && cd /w && npm ci && npx vitest run && npm run build'
```

For a containerized dev server, set `SENTINEL_API_PROXY` to the backend URL reachable from the container.

## One-image run

```bash
docker build -t sentinelai .     # add --load if your buildx builder uses the docker-container driver
docker run --rm -p 8000:8000 --env-file .env sentinelai   # omit --env-file for no-key mode
# http://localhost:8000  (health: /api/health; platform PORT env is respected)
```

## Docs

`docs/FEATURE_SPEC.md` · `docs/ARCHITECTURE.md` · `docs/EVALUATION.md` · `docs/DECISIONS.md` · `docs/AI_USAGE.md` · `docs/PROGRESS.md` · `docs/RELEASE.md` (deploy, smoke, rollback)
