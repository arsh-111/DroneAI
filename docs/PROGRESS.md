# Progress

## Time budget — wall clock from git commit timestamps (IST, 2026-12-09)

Method (human, Phase 1 review): phase time = wall clock between commits, including human review waits. Figures marked *estimate* are not from commits.

| Phase | Budget | Actual (commits) | Span |
|---|---:|---:|---|
| 0 | 30 | 80 | `7ea22eb` 10:49:20 → merge `79c016e` 12:09:30 |
| 1 | 75 | 33 | `79c016e` 12:09:30 → merge `925f6b1` 12:42:18 |
| 2 | 90 | 36 | `925f6b1` 12:42:18 → merge `1d791c7` 13:18:24 |
| 3 | 75 | 143 | `1d791c7` 13:18:24 → merge `d1f875e` 15:40:57, includes human reviews and the Groq switch |
| 4 | 120 | 67 (to report) | `d1f875e` 15:40:57 → `5574e41` 16:48:04; merge pending |
| 5–7 | 330 | — | |
| **Total** | **720** | **359 used through Phase 4 (to report)** | 361 remaining vs 330 budgeted for Phases 5–7 (31 min ahead) |

Earlier figures in this file (~65 / ~105 / ~170 min) were my estimates, not measurements, and overstated Phase 1; they are superseded by the commit spans above.

**Approved trim order if time runs short (human, 2026-12-09):** (1) all P2 items; (2) Experiment C unless time remains after Phase 5; (3) Recharts and visual polish in Phase 4 (keep the 45-min Cesium cap; SVG fallback first); (4) merge the early hosting smoke test and Phase 6 into one deploy, re-verified at the end. Never cut: tests, the stateless baseline, Experiments A, B and D, Phase 7.

| Phase | Branch | Status | Notes |
|---|---|---|---|
| 0 Architecture | `feat/phase-0-architecture` (from `7ea22eb`) | **Done, merged** | `4003614`, merged `--no-ff` into `master` as `79c016e` (local only, not pushed) |
| 1 Simulation | `feat/phase-1-simulation` (from `48d0b1b`) | **Done, merged** | `d66d02a`, merged `--no-ff` into `master` as `925f6b1` (local only, not pushed) |
| 2 Memory & rules | `feat/phase-2-memory-rules` (from `925f6b1`) | **Done, merged** | merged `--no-ff` into `master` as `1d791c7` (local only) |
| 3 Analyst | `feat/phase-3-agent` (from `1d791c7`) | **Done, merged** | merged `--no-ff` into `master` as `d1f875e` (local only, not pushed) |
| 4 Dashboard | `feat/phase-4-dashboard` (from `d1f875e`) | Implemented, awaiting human review | not merged, not pushed |
| 5–7 | — | Not started | |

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

## Phase 2 — 2026-12-09

**Built:** deterministic perception (negation, counts, unknown attributes, injection sentences skipped as data), conservative tracks/episodes persisted in SQLite, all seven policy-v1 rules with evidence, dedup by hashed incident key, local sink after commit with failure records, mission/replay/frames/image/events/alerts/spatial routes with ownership, Origin check, per-mission lock, request-ID idempotency and 409 + snapshot on stale revision; dev scenarios D5–D8 with complete expected alert lists; offline evaluation harness with the stateless baseline and the frozen-policy held-out gate.

**Checks (actual):** `bash scripts/check.sh` (containers): ruff clean, 44 files formatted, pytest 123 passed; ESLint, `tsc -b`, Vitest 2/2, Vite build pass. Docker image build + smoke: 8 dev scenarios listed, D8 replay → one `night_loitering` alert delivered, image route 200 PNG, non-root uid 10001, no `data/evaluation` in the image. Image route viewed in Microsoft Edge 158.0.4370.61 (`artifacts/phase2/edge-frame-image-D2-120000.jpg`).

**Dev run (development check, not a result):** `python -m sentinel.evaluation --split dev --out artifacts/evaluation/phase2_dev_run.json` — stateful 12 TP / 0 FP / 0 FN; stateless baseline on identical perception 12 TP / 35 FP / 0 FN; per-frame step p50 0.39 ms, p95 1.39 ms (n=220, in-memory SQLite, this laptop). The rules were built against these scenarios.

**Bug found by the Docker smoke:** the image did not contain `data/scenarios`, so mission creation returned 404 in the container (Phase 1's scenarios smoke returned 200 with an empty list and missed it). Fixed: the Dockerfile copies `data/scenarios/dev/` only.

**Open (resolved at merge):** held-out files keep `demo-1` as a documented alias of policy-v1 (D-021, human decision: no re-freeze). H7 paper check of `telemetry_interruption` agrees with the frozen window (D-022).

**Human review:** approved 2026-12-09; merged to `master` (`1d791c7`).

## Phase 4 — 2026-12-09

**Branch:** `feat/phase-4-dashboard` from `d1f875e`. **Plan approved** with answers: deps incl. openapi-typescript + @playwright/test + drift check; Render approach (push/deploy each need a separate yes); one billed Groq question in Edge; default mission D3 with one-click D2.

**Built:** React console over the existing routes: shell (rail, top strip with mission picker, SIMULATION / REPLAY, mission clock, drone state, API status, reasoning-mode label), Overview (counters, simulated frame viewport, replay toolbar with play/step/batch/speed/scrubber/reset, inspection cursor separate from the watermark, open-incident panel), Incidents (filters, table, detail drawer with evidence, sink status, View on map), Frame Explorer (keyword/object/zone/time filters, pagination, lazy thumbnails, Episodes tab), AI Analyst (mode label per answer, three-dot pending, cancel, retry, citations that open real frames/alerts, on-demand summary), SVG property view, lazy token-free Cesium 3D with automatic SVG fallback. Typed DTOs generated from OpenAPI. Small backend change: `/api/health` reports the startup reasoning mode (provider name only).

**Checks (actual):** `bash scripts/check.sh` (containers): ruff clean, pytest 175 passed, ESLint 0 errors (2 fast-refresh warnings), tsc strict, Vitest 20 passed (7 files), Vite build, OpenAPI drift check pass. Playwright (headless Chromium in `mcr.microsoft.com/playwright:v1.65.2-noble`, NOT Edge): 1 flow test passed (34.7 s). Docker image builds and passes smoke on `PORT=9000`. Edge 158 checks on dev and production builds (see EVALUATION).

**Bugs found and fixed this phase:** reset left mounted views on the pre-reset snapshot (`removeQueries` detached observers; found by Playwright); reset refetched a not-yet-ingested frame (404); the "link not found" notice vanished after the URL rewrite; nav labels lost accessible names below 640 px; doubled "(restricted)" label.

**Cuts:** Recharts (approved first cut); replay-timeline alert markers (alerts are listed in the panel and on the map instead). Nothing else cut; elapsed stayed under 120 min.

## Phase 3 — 2026-12-09

**Branch:** `feat/phase-3-agent` from `1d791c7`. `.env` now has both `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` (checked by name only).

**Approved conditions (human, plan review):** $1.00 app-wide estimated spend cap, 15 analyst queries + 3 LLM summaries per session, `max_tokens` 2048, effort low; Haiku prices verified from Anthropic's pricing docs and kept in config, spend computed from actual usage tokens; human sets a $5 Console limit (the real backstop). Spend ledger lives in the ephemeral app data directory (Render) — record in DECISIONS; hosted LLM mode OFF unless a cap is set by environment variable. Replay reset clears analyst turns and cached summaries. When the 2-call provider concurrency limit is hit: deterministic answer with `fallback_reason=busy`, never a silent queue. One real-API smoke test on D2 after unit tests pass. Experiment D: deterministic and LLM results reported separately; no LLM accuracy without an approved scored run.

**Step 1 (this commit):** Experiment D question set `data/evaluation/analyst_questions_dev.json` (20 questions, dev D1–D8 only) with scoring rules — stop for human review before building the analyst.

**Addendum (approved):** Groq as optional second provider (`groq==1.7.0`, models `openai/gpt-oss-120b`, `openai/gpt-oss-20b`), `LLM_PROVIDER` selection, provider name in every response, no chaining, compact tool outputs for both providers. D-023 (repeat-visit overlap defect) fixed in `682c085`.

**Built (commits `dac33bd`, `682c085`, `4b3faf5`, `3a4e157`):** Experiment D question set; D-023 fix; 7 read-only tools; Anthropic + Groq adapters; bounded loop, citation check, deterministic fallback, caps, ledger; analyst and summary routes. **Checks:** `bash scripts/check.sh` (containers) ruff clean, pytest 175 passed, ESLint, tsc, Vitest 2/2, Vite build pass. **Smoke test (Anthropic, 1 call):** `provider_error`, 0 tokens — live LLM path unverified. **Provider switch (human, after review):** Groq default, Anthropic optional and unverified (D-025, `5266ee8`). **Groq smoke test (1 call):** `mode=llm`, 2 rounds, 1 tool call, 3,261 in / 352 out tokens, 4,982 ms, 0 citations removed; answer correct on count and times, missing the identity-unverified caveat. **Live-LLM gate: PASS (Groq), UNVERIFIED (Anthropic).** **Open:** Docker image not rebuilt this phase.

**Phase 5 additions (human):** the human writes 6–8 fresh Experiment D questions (same categories) so deterministic intents are tested on questions they were not tuned on; Experiment D LLM results, if a scored run is approved, are Groq only and in a separate table from deterministic results.

## Phase 5 — 2026-12-10

**Branch:** `feat/phase-5-evaluation` from `b6f8598` (= origin/master after the human pushed; includes the D-027 fixture merge). Plan approved with conditions: scorer fix tested and dev re-run before the freeze; no held-out run before `freeze.json` is committed; LLM-scored Experiment D only after deterministic Tables 1 and 2, hard cap $1.00, prompt unchanged; Table 2 waits for the human's `analyst_questions_user.json`.

**Hosted deployment (human deployed on Render; Claude checked with curl, not Edge):** all HTTP checks passed — health, deep link, real 404s, Cesium static files, mission create, replay step with Origin, idempotent repeat, stale 409, foreign-Origin 403, cross-session 404, cookie `HttpOnly; SameSite=lax; Secure`. **Unverified:** cold-start time, 3D loading or fallback in a browser, the UI mode label. Details: EVALUATION.md "Hosted deployment checks".

**Step 1 — scorer fix (D-022):** matching key is now (scenario, rule, zone) within ±30 s; per-rule TP/FP/FN/P/R/F1 added; dev expectations gained `zone` (zone named in the firing frame's text; null for health rules). Dev re-run: identical totals and per-rule results before and after (`artifacts/evaluation/phase5_dev_run.json`).

**Step 2 — held-out loader + freeze (D-028):** loader written from label key names/types only (`scripts/label_structure.py`), guarded `--split heldout`; freeze `02591c1` (`sentinel/` tree `cbe3e27`, policy hash `81aaf117…`).

**Step 3 — Experiment A (held-out, single run):** raw output `9909ad4` committed unedited before analysis. Stateful 8/0/0 (P = R = F1 = 1.0); stateless 8/74/0 (P 0.098, F1 0.178). 29 stateless FPs are a harness artifact (baseline telemetry read capped at 1,000 samples; D-030, not fixed). Freeze wording erratum D-029. Details: EVALUATION.md.

**Step 4 — Experiment B:** first full run killed after ~41 min in the 10k tier (unbounded identity check, uncapped calls); outputs discarded. Script fixed (per-statement deadline, 600 s tier cap, bounded identity, one process per tier) and re-run: all tiers complete; ingest 593 → 125 frames/s (superlinear); indexed time/object queries p95 ≤ 29 ms at 10k; indexed zone query 4.0–4.4 s per call at 10k (lower bound, capped, n = 12; telemetry scan; misses the 100 ms target; not fixed); unindexed object/zone at 10k: single cold runs of 28.1 s and 31.2 s.

**Step 5 — Experiment D Table 1 (deterministic, dev):** 12 correct, 7 partial, 1 incorrect (Q15 false absence); citation validity 65/65; coverage 29/31; p50 1.1 ms. No provider call.

**Step 6 — hardening:** 3 gap tests added (`tests/test_hardening.py`); 16/16 hardening tests pass; no `sentinel/` bug found.

**Step 7 — spatial:** backend checks 104/104; TS transform vs backend at 66 points within 5 cm; Edge timings and WebGL renderer unverified (extension not connected).

**Step 8 — Table 2 question file (human instruction changed):** the human asked Claude to create `analyst_questions_user.json` from 9 AI-drafted questions given verbatim (not written by the human); scenarios assigned from stored dev data with one-line reasons; committed alone before any run (`b168a33`). U07/U09 wording unchanged (D-031).

**Step 9 — Q15 failure case and Table 1 per-question scoring:** Q15 recorded (cause not shown by the output; fix under future work); `expD_table1_scoring.md` (`fc18fe9`).

**Step 10 — concurrency:** real two-thread step race test added; passes 3/3 runs; a 30-round probe saw the loser hit the lock-busy 409 every round (`7c18f88`, lint fix `6cf8a0c`).

**Step 11 — Table 2 (deterministic, AI-drafted questions):** expected facts committed before the run (`a067ccf`); correct 2, partial 2, incorrect 1 (U03, a wrong "no" in effect), declined 4; unsupported claims 0; validity 15/15; coverage 9/14 (`a6d9ce5`).

**Step 12 — Experiment E (Groq LLM, prompt unchanged, $1.00 shared cap):** attempt 1 rate-limited from Q03 (27/29 fell back; kept, not scored); attempt 2 paced 60 s, 29/29 LLM (D-032). Dev: correct 2, partial 11, incorrect 7; AI-drafted: correct 3, partial 2, incorrect 4. Main failure: false absence. Spend 0.040081 USD total (ledger estimate). Citation counts undercount IDs written with U+2011 hyphens (`828f3af`).

**Step 13 — Edge items:** extension not connected (`list_connected_browsers` returned none) → Edge cold-load/warm-cursor timings, WebGL renderer, Edge version and the three Render browser checks remain **unverified**. Render serves build `70f88df` (master before Phase 5); nothing is claimed about this branch on Render.

**Checks:** `scripts/check.sh` passed (pytest 196, Vitest 88, ESLint 0 errors / 2 warnings, tsc, build, contracts). Frozen tree `cbe3e27` unchanged after every commit; guard passes.

**Time (commit timestamps):** first Phase 5 commit 2026-12-10 01:01, last 12:13 local, ~11.2 h wall clock including the killed Experiment B run, the paced LLM run and waits; not focused-work time.

### Phase 5 — carried-forward items

- ~~Add zone to the scorer's matching key before the held-out freeze/run (D-022 finding 2).~~ Done (`60c305c`).
- ~~Record the git commit hash of `sentinel/` next to the policy hash at the freeze.~~ Done (`freeze.json`: tree `cbe3e27`).
- ~~Experiment D scored runs.~~ Done: Tables 1–2 (deterministic) and Experiment E (Groq).

## Phase 6 — 2026-12-10

**Branch:** `feat/phase-6-deployment` from `origin/master` = `80dc8b5` (verified with `git ls-remote`). Plan approved with changes: deploy-only (D-033), build identity from the dashboard, at most 1 billed Groq question after the curl suite, Edge items unverified.

**Live build:** `80dc8b5`, from the human's reading of the Render Deploys tab (live 12:49:54 IST, trigger Auto-Deploy). The app does not report its commit.

**Local release check:** image built from `80dc8b5` (98.6 MB); smoke 26/26 without and with `.env`; no secret value in any image file; no `.env`/brief/labels/DB files (`artifacts/deploy/local_release_check_2026-12-10.json`).

**Hosted suite:** 26/26 (`artifacts/deploy/hosted_smoke_2026-12-10.json`, raw transcript with timestamps and headers). Health: `reasoning_mode llm`, `reasoning_provider groq`. First request 857 ms (not called a cold start).

**Billed question (1, approved):** LLM mode, groq, no fallback, 3,263 / 390 tokens, est. $0.000695–$0.001354 (`artifacts/deploy/hosted_llm_question_2026-12-10.json`). Same content gap as the Q01 failure case.

**Added:** `docs/RELEASE.md`, `scripts/smoke_hosted.sh`, D-033, EVALUATION "Phase 6 re-check", README note.

**Unverified:** cold start, 3D/WebGL fallback in a browser, UI mode label, Edge timings/renderer/version.

**Not started:** proposed Phase 6b (F1–F4).

## Phase 7 (UI/UX redesign), slice 1 — 2026-12-10

**Branch:** `feat/phase-7-ui` from local `master` = `7ec10c8`. Design plan and fonts approved with conditions (D-034). Slice 1 of 6: tokens, themes, layout shell, top bar, navigation, welcome state with Run demo, skip link, overflow, randomUUID fix, contrast test, audit screenshots.

**Done:**
- Dark and light theme tokens in `src/index.css`; system preference plus a saved toggle, applied before first render.
- Self-hosted fonts (D-034).
- Skip link as the first tab stop.
- Navigation with text labels at every width: a side rail from 1024 px, a tab row below that.
- Plain top bar and plain mode labels (D-035).
- Welcome state with Run demo (D3 replayed to the first alert, then the alert opens) and Truck visits (D2 replayed, then Search opens).
- Severity shapes: triangle for High, octagon for Critical, circle for Medium, i for Info.
- `lib/uuid.ts`, so the app works on plain-http origins.

**Tests:** Vitest 88 → 98: contrast ×3, severity shapes ×3, uuid ×2, Run demo ×1, shell ×1. Playwright operator flow passes against the local image.

**Browser checks (headless Chromium, `artifacts/phase7/slice1/checks.json`):**
- 0 px overflow at 1440/1280/768/390 in both themes.
- Run demo opens the first alert at every width and on a non-secure origin.
- No external requests.
- Tabular figures work.
- The app works with fonts blocked.

**Open:** `.woff2` is served as `application/octet-stream` (D-034); decision needed.

**Not yet redesigned (later slices):** the counters row, the replay toolbar wording ("watermark", "batch"), the alert drawer, Search, Analyst.

## Phase 7 follow-up (human request, 2026-12-10): silent link recovery, Groq in dev

Slices 2–6 (8c133f1) were reverted by 16f537f at the human's request; the slice 1 UI stays.
- **Link notice removed:** a `?m=` link to a mission this session does not own (expired session, restarted server, another viewer's link) now starts a new D3 mission and rewrites the URL without the banner. Isolation is unchanged: the foreign mission is still never served.
- **Groq in dev (D-036):** `compose.dev.yaml` no longer forces `LLM_SPEND_CAP_USD=0`; it uses the value in `.env`.
- **Test changes (behaviour kept, none deleted):**
  - `App.test.tsx`, unknown-link test: it now waits for the URL rewrite and asserts the notice is absent, where it used to assert the notice text.
  - `e2e/console.spec.ts`, step 6: it now polls the URL until `m` changes and asserts the notice is absent, where it used to wait for the notice.

## Phase 7 follow-up 2 (human-approved plan, 2026-12-10): every alert type in the demo, rule icons on the map

- **New dev scenario D9 "Full night patrol"** (`data/scenarios/dev/D9_full_night_patrol.json`), a data file only with no engine change. Replayed with the deterministic pipeline, it fires each of the 7 rules exactly once:
  - loitering at the main gate, 00:02:40;
  - restricted warehouse entry, 00:08:30;
  - repeat blue F150 visit, 00:12:00;
  - smoke at the garage, 00:15:30 (the negated 00:14:30 frame does not fire);
  - low battery, 00:18:00;
  - critical battery, 00:21:00;
  - telemetry interruption, 00:25:00.

  It records 2 vehicle visits. These expectations are in `dev_expectations.json`, so the existing per-scenario test checks D9 exactly.
- **Default mission and Run demo now use D9** (human decision 1). Run demo replays the whole mission and then opens the earliest alert. D3 is still selectable.
- **Rule icons on the 2D and 3D maps** (`features/spatial/incidents.ts`). Each rule has its own icon: person for loitering, lock for restricted entry, truck for repeat visits, flame for smoke, a battery icon for each battery rule, and broken wi-fi for telemetry interruption.
  - Each icon sits on a disc in its severity colour; Critical adds an outer ring.
  - Zone alerts sit at the zone centroid ("approximate zone location").
  - Drone-health alerts sit at the drone's last accepted position at or before the alert time ("drone position at alert"; human decision 2).
  - Markers that share a spot are spread apart.
  - The 3D view shows icons only, because seven text labels overlapped; the same labels are the clickable buttons below the map.
- **Tests:** pytest 196 → 197 (the D9 expectations case). Vitest 98 → 102: the new `incidents.test.tsx` covers the icon for every rule, the marker placement rules, the marker spread and the 2D markers. The Playwright flow now checks 7 marker buttons.
- **Changed tests (behaviour kept, none deleted):**
  - `test_sessions.py` and `test_simulator.py`: the scenario lists now include D9.
  - `App.test.tsx`: the default scenario is now D9, and the test name was updated.
  - `demo.test.tsx`: Run demo now replays to the end. This is the approved behaviour change; the test still checks the step protocol, the reuse of the mission and that the earliest alert opens.
  - `SpatialWorkspace.test.tsx`: the marker button is now named by its rule; the fixture ref gains `rule_id` and `severity`.
  - `e2e` step 1: D9 replaces D3. Step 2: it checks 7 markers, and the frame-heading regex now expects D9.
- **Evidence:** `artifacts/phase7/incidents/2d-markers.png` and `3d-markers.png` (headless Chromium against the local image, with the Cesium canvas rendered).
- **Note:** `python -m sentinel.evaluation --split dev` now includes D9. The held-out set, its labels and Experiment A are untouched.

## Phase 7 fix (human bug report, 2026-12-10): demo buttons replayed everything at once

- **Cause:** Truck visits (D2) and Run demo (D9) sent 20-frame batches back to back with no pause. D2 finished in about a second and jumped to Search.
- **Fix:** both buttons now step one frame at a time at the Play button's pace (`FRAME_MS` = 800 ms ÷ the selected speed). At 1× this takes about 42 s for D2's 53 frames and 49 s for D9's 61 frames; at 4× it is about 4× shorter.
- **Interruptions:** a reset, a mission change or a competing replay request stops the run. In that case the run neither jumps to Search nor opens an alert.
- **Tests:** Vitest 102 → 103.
  - Changed: the Run demo test now also asserts one frame per step (its frame count was 20 before).
  - New: the Truck visits test asserts the pause of 800 ms ÷ speed between frames and the jump to Search at the end.

## Phase 7 change (human request, 2026-12-10): analyst table alignment and natural-language answers (D-038)
- The answer view renders the model's Markdown subset as real elements, so tables are aligned and no raw pipes appear on screen.
- The analyst prompt gains a writing-style paragraph asking for natural-language answers.
- **Tests:** Vitest 103 → 106 (new `AnswerText.test.tsx`: tables, lists and headings, and no HTML injection). Existing tests are unchanged.
- **Unverified:** a real Groq answer under the new prompt (billed; awaiting approval).

## Phase 7 change (human request, 2026-12-10): clickable records in analyst answers (D-039)
- **Root cause of "No supporting records were retrieved" on Groq answers:** the model writes IDs with U+2011 hyphens, so the server never recognised them. They are now normalised inside IDs before the citation check.
- Verified alert and frame IDs in the answer text are now links that open the alert or frame drawer. Unverified IDs stay plain text.
- **Tests:** pytest 197 → 198 (look-alike dashes). Vitest 106 → 107 (link behaviour).
- **Unverified:** a real Groq answer with links (billed; awaiting approval).
