# Progress

## Time budget (focused minutes)

| Phase | Budget | Actual | Note |
|---|---:|---:|---|
| 0 | 30 | ~65 | +35: Windows App Control investigation (~20), Cesium static-copy fix, docs |
| 1 | 75 | ~105 | Step A ~20 (+ freeze ~5); Step B ~80 after approved cuts. Over by ~30 |
| 2–7 | 615 | — | |
| **Total** | **720** | **~170 used** | **~550 remaining** vs 615 budgeted for Phases 2–7 → ~65 min short |

| Phase | Branch | Status | Notes |
|---|---|---|---|
| 0 Architecture | `feat/phase-0-architecture` (from `7ea22eb`) | **Done, merged** | `4003614`, merged `--no-ff` into `master` as `79c016e` (local only, not pushed) |
| 1 Simulation | `feat/phase-1-simulation` (from `48d0b1b`) | Implemented, awaiting human review | Held-out frozen at `dcb413f`; not merged |
| 2–7 | — | Not started | |

## Phase 0 — 2026-12-09

**Built:** FastAPI app (`/api/health`, JSON error envelope with request IDs, JSON 404 for unknown `/api/*`, same-origin SPA hosting with real 404 for missing assets and path-traversal guard), server-only settings, React 19 + Vite 8 + TS 6 strict shell with Tailwind design tokens and a live API status badge, Vite `/api` proxy, `uv.lock` + `package-lock.json`, `.gitignore`/`.dockerignore`/`.env.example`, multi-stage Dockerfile (non-root, `PORT`, healthcheck), docs.

**Checks (actual):** pytest 7/7 pass; ruff check + format clean; ESLint clean; `tsc -b` clean; Vitest 2/2 pass (Linux container); `vite build` pass (Linux container + Docker stage); Docker image builds (318 MB) and passes smoke (health, JSON 404 GET/POST, deep link, asset 404, non-root uid 10001, no `.env` in image, healthy, `PORT=9000` respected); shell reaches API through the Vite proxy in Microsoft Edge 158.0.4370.61; Cesium spike PASS in Edge (D-010).

**Blockers / caveats:** Windows App Control blocks venv launchers and rolldown native binding (workarounds D-004/D-005). `.env` has no `ANTHROPIC_MODEL` (needed before Phase 3). Native-Windows `vite dev` not possible on this machine.

**Human review:** approved 2026-12-09; merged to `master` (`79c016e`). Human reported adding `ANTHROPIC_MODEL` to `.env`, but the saved file still contains only `ANTHROPIC_API_KEY` (checked by key name only) — open item before Phase 3.

**Pre-Phase-1 environment check:** Pillow 13.0.0 installs and runs natively under App Control with the managed Python 3.11 (FreeType + WebP available; 960×540 render+save 68–87 ms warm, 1.2 s first cold load). Docker Compose v5.3.1 available.

## Phase 1 — 2026-12-09

**Step A:** held-out H1–H8 drafted before any rule code, reviewed and signed off; frozen v1 with `data/evaluation/MANIFEST.sha256` (D-013).

**Step B built:** schemas, spatial contract (prop-1 v1, ENU↔WGS84), seeded simulator, per-session SQLite repository with indexes and size cap, ingestion (validation, duplicate/conflict/late, telemetry association, bounded atomic replay step, reset), plain renderer + bounded cache, sessions + ownership + `GET /api/v1/scenarios`, dev scenarios D1–D4 + `dev_expectations.json`, `compose.dev.yaml` + `scripts/check.sh`.

**Deferred to Phase 2 (approved cuts):** frame image route, dev scenarios D5–D8 (short benign, smoke, battery, telemetry gap).

**Budget note:** Phases 2–7 now have ~550 min for 615 budgeted. Proposed absorption (needs human decision at Phase 2 plan): trim Phase 4 decorative polish/charts and P2 items, keep evaluation, deployment and report time intact.
