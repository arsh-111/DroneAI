# Progress

## Time budget — wall clock from git commit timestamps (IST, 2026-12-09)

Method (human, Phase 1 review): phase time = wall clock between commits, including human review waits. Figures marked *estimate* are not from commits.

| Phase | Budget | Actual (commits) | Span |
|---|---:|---:|---|
| 0 | 30 | 80 | `7ea22eb` 10:49:20 → merge `79c016e` 12:09:30 |
| 1 | 75 | 33 | `79c016e` 12:09:30 → merge `925f6b1` 12:42:18 |
| 2–7 | 615 | — | |
| **Total** | **720** | **113 used** | 607 remaining vs 615 budgeted for Phases 2–7 (8 min over) |

Earlier figures in this file (~65 / ~105 / ~170 min) were my estimates, not measurements, and overstated Phase 1; they are superseded by the commit spans above.

**Approved trim order if time runs short (human, 2026-12-09):** (1) all P2 items; (2) Experiment C unless time remains after Phase 5; (3) Recharts and visual polish in Phase 4 (keep the 45-min Cesium cap; SVG fallback first); (4) merge the early hosting smoke test and Phase 6 into one deploy, re-verified at the end. Never cut: tests, the stateless baseline, Experiments A, B and D, Phase 7.

| Phase | Branch | Status | Notes |
|---|---|---|---|
| 0 Architecture | `feat/phase-0-architecture` (from `7ea22eb`) | **Done, merged** | `4003614`, merged `--no-ff` into `master` as `79c016e` (local only, not pushed) |
| 1 Simulation | `feat/phase-1-simulation` (from `48d0b1b`) | **Done, merged** | `d66d02a`, merged `--no-ff` into `master` as `925f6b1` (local only, not pushed) |
| 2 Memory & rules | `feat/phase-2-memory-rules` (from `925f6b1`) | In progress | |
| 3–7 | — | Not started | |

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

**Human review:** approved 2026-12-09 (held-out H1–H8 re-confirmed, no changes); merged to `master` as `925f6b1`, not pushed. The old budget note is superseded by the wall-clock table and the approved trim order above.
