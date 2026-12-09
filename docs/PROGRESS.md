# Progress

## Time budget (focused minutes)

| Phase | Budget | Actual | Note |
|---|---:|---:|---|
| 0 | 30 | ~65 | +35: Windows App Control investigation (~20), Cesium static-copy fix, docs |
| 1–7 | 690 | — | |
| **Total** | **720** | **~65 used** | **~655 remaining** (35 over budget so far; to be absorbed by trimming P2/polish, not P0) |

| Phase | Branch | Status | Notes |
|---|---|---|---|
| 0 Architecture | `feat/phase-0-architecture` (from `7ea22eb`) | **Done, merged** | `4003614`, merged `--no-ff` into `master` as `79c016e` (local only, not pushed) |
| 1 Simulation | `feat/phase-1-simulation` (planned, from `79c016e`) | Plan awaiting approval | |
| 2–7 | — | Not started | |

## Phase 0 — 2026-12-09

**Built:** FastAPI app (`/api/health`, JSON error envelope with request IDs, JSON 404 for unknown `/api/*`, same-origin SPA hosting with real 404 for missing assets and path-traversal guard), server-only settings, React 19 + Vite 8 + TS 6 strict shell with Tailwind design tokens and a live API status badge, Vite `/api` proxy, `uv.lock` + `package-lock.json`, `.gitignore`/`.dockerignore`/`.env.example`, multi-stage Dockerfile (non-root, `PORT`, healthcheck), docs.

**Checks (actual):** pytest 7/7 pass; ruff check + format clean; ESLint clean; `tsc -b` clean; Vitest 2/2 pass (Linux container); `vite build` pass (Linux container + Docker stage); Docker image builds (318 MB) and passes smoke (health, JSON 404 GET/POST, deep link, asset 404, non-root uid 10001, no `.env` in image, healthy, `PORT=9000` respected); shell reaches API through the Vite proxy in Microsoft Edge 158.0.4370.61; Cesium spike PASS in Edge (D-010).

**Blockers / caveats:** Windows App Control blocks venv launchers and rolldown native binding (workarounds D-004/D-005). `.env` has no `ANTHROPIC_MODEL` (needed before Phase 3). Native-Windows `vite dev` not possible on this machine.

**Human review:** approved 2026-12-09; merged to `master` (`79c016e`). Human reported adding `ANTHROPIC_MODEL` to `.env`, but the saved file still contains only `ANTHROPIC_API_KEY` (checked by key name only) — open item before Phase 3.

**Pre-Phase-1 environment check:** Pillow 13.0.0 installs and runs natively under App Control with the managed Python 3.11 (FreeType + WebP available; 960×540 render+save 68–87 ms warm, 1.2 s first cold load). Docker Compose v5.3.1 available.
