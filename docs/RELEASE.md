# Release runbook — SentinelAI on Render

One Docker image (`Dockerfile`, multi-stage: SPA build → Python runtime) serves the SPA, Cesium static assets and the API from one origin. Render builds it from GitHub `master`.

**Roles:** the human owns pushes, Render settings, deploys and rollbacks. Claude builds and checks locally and runs the smoke script against the public URL; it never pushes or acts on Render.

## Live build (as of 2026-12-10)

- **Commit `80dc8b5`** ("Merge chore/phase-5-notes: Phase 5 evaluation notes (docs only)"); deploy succeeded and live 2026-12-10 12:49:54 IST (service reported live 12:50:47 IST, 52.5 s); trigger **Auto-Deploy**.
- **Source of this fact:** the human's reading of the Render dashboard Deploys tab. **The app itself does not report its commit** (`/api/health` returns only the package version `0.0.1`), so the smoke transcript cannot confirm it. The hosted SPA bundle is byte-identical to a local build of `80dc8b5` (`artifacts/deploy/hosted_smoke_2026-12-10.json` vs `local_smoke_nokey_2026-12-10.json`); this is consistent with the dashboard but not proof, because the bundle may not differ from earlier commits.

## 1. Build and check locally

```bash
git switch master && git pull                      # the commit you intend to release
bash scripts/check.sh                              # ruff, pytest, eslint, tsc, vitest, build, contracts
docker build --load -t sentinelai:$(git rev-parse --short HEAD) .   # --load needed with a docker-container builder
docker run -d --rm --name sa -p 8010:8000 sentinelai:<sha>                 # no-key mode
PYTHON=python3 bash scripts/smoke_hosted.sh http://127.0.0.1:8010 local_smoke.json
docker stop sa
```

Optional: run again with `--env-file .env` to check that health reports LLM mode (the suite makes no analyst call).

## 2. Push and deploy

- **Auto-Deploy was observed ON** for the 2026-12-10 deploy (dashboard trigger "Auto-Deploy"). While it is on, **every push to `master` redeploys the service**, so push only a commit that passed step 1.
- If auto-deploy is turned off, deploy manually in the dashboard: *Manual Deploy → Deploy latest commit* (or a specific commit).
- After the deploy shows *Live*, read the commit in the Deploys tab and record it (with "from the dashboard").

## 3. Smoke the public URL

```bash
PYTHON=python3 bash scripts/smoke_hosted.sh https://droneai.onrender.com artifacts/deploy/hosted_smoke_<date>.json
```

The script saves a raw transcript (UTC timestamp, request, status, elapsed time, full response headers with the session cookie value redacted, body) and exits non-zero if any check fails. Checks: health; SPA index and bundle; deep links `/incidents`, `/frames`, `/analyst`; Cesium worker, widget CSS and asset JSON; real 404s for an unknown API route, a missing hashed asset and a missing Cesium worker; scenarios; mission create; cookie `HttpOnly`, `SameSite=lax`, `Secure` on HTTPS; replay step; idempotent repeat; stale-revision 409; foreign-Origin 403; cross-session 404; replay to the end; alert raised, alert detail with evidence, evidence frame; frame search by object and keyword.

One analyst question (may be billed in LLM mode; only with approval):

```bash
PYTHON=python3 bash scripts/smoke_hosted.sh https://droneai.onrender.com out.json --ask "How many distinct visits did the blue Ford F150 make today, and when?"
```

A slow first request is reported as a time only; it is a **cold start** only if the service is known to have been idle for 15+ minutes (Render free tier sleeps when idle).

## 4. Rollback

Manual: Render dashboard → Deploys → pick the previous good deploy → **Redeploy** (or *Manual Deploy → Deploy a specific commit* with the previous SHA). Then re-run step 3. With auto-deploy on, the next push to `master` deploys again, so revert on `master` (new commit, no force-push) before pushing.

## 5. Environment variables (names only; set in Render → Environment)

| Name | Purpose |
|---|---|
| `PORT` | Set by Render; Uvicorn binds to it |
| `LLM_PROVIDER` | `groq` (default) or `anthropic` |
| `GROQ_API_KEY`, `GROQ_MODEL` | Groq provider (server-side only) |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Optional provider; unverified (D-025) |
| `LLM_SPEND_CAP_USD` | App-wide spend cap; `0`/unset = LLM mode off (deterministic, labelled) |
| `SENTINEL_ALLOWED_ORIGINS` | Comma-separated extra Origins allowed on mutating requests (default: the Vite dev origin); same-origin requests pass without it |
| `SENTINEL_STATIC_DIR`, `SENTINEL_DATA_DIR` | Set in the image; no need to change |

Keys never go in the image (`.dockerignore` excludes `.env*`; checked in `artifacts/deploy/local_release_check_2026-12-10.json`), in Vite env vars, or in logs.

## Not covered by this runbook (unverified)

Cold-start time, 3D loading or WebGL fallback in a browser, the UI mode label, Edge timings and the WebGL renderer string need a browser check (Edge extension) and remain unverified until observed.
