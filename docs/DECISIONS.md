# Decision Log

Format: context → alternatives → choice → consequences. Human = project owner.

## D-001 Integration baseline and branching (Phase 0, human)
`master` is the integration branch (treated as "main"). Each phase is developed on `feat/phase-N-*` from the latest approved `master`, then merged locally with `--no-ff` after human approval. Nothing is pushed without explicit approval. GitHub repo confirmed private by the human.

## D-002 Hosting target: Render Docker web service (Phase 0, human)
Alternatives: Railway (trial credits only), Fly.io, Hugging Face Docker Spaces. Choice: Render, one Docker image, single origin. Consequences: free tier sleeps when idle (cold start), ephemeral disk — acceptable for a resettable synthetic demo. Human creates the account before Phase 4; no deploy without approval.

## D-003 Runtime API key handling and no-key mode (Phase 0, human)
`ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` are read only server-side in `sentinel/config.py` via python-dotenv (real env vars take precedence for hosting). The key field is excluded from `repr`; it is never returned, logged, printed, committed, or put in Vite env. `.env` is git-ignored (verified with `git check-ignore -v .env` → `.gitignore:2:.env`) and docker-ignored. `.env.example` has empty values. The deterministic path is a first-class mode and is used whenever the key is missing, invalid, rate-limited or times out; the UI labels the answering mode. No live API call in Phase 0. A per-session call budget and total spend cap will be proposed in the Phase 3 plan for approval.
**Open:** `.env` currently contains `ANTHROPIC_API_KEY` only — **no `ANTHROPIC_MODEL` line**. Not guessed; human to add it before Phase 3.

## D-004 Local Python environment under Windows App Control (Phase 0)
Context: the human's Windows 11 machine has an Application Control policy that blocks uv's virtual-environment launcher (`.venv\Scripts\python.exe`, any location; os error 4551). The uv-managed CPython 3.11.15 interpreter itself runs. Alternatives: disable the policy (rejected — never bypass OS controls), use system Python 3.12 (rejected — stack is 3.11), skip local checks (rejected). Choice: `uv lock` for the reproducible lockfile; locally `uv pip install --target .pydeps` from `uv export` and run the managed 3.11 interpreter with `PYTHONPATH=.pydeps;.` (README). Docker/Linux uses the normal `uv sync --frozen`. Consequence: the local env is not a venv; `.pydeps/` is git-ignored. Note: one transient first-load block of `_ctypes.pyd` was observed, then it loaded normally.

## D-005 Local frontend build tooling under App Control (Phase 0)
Context: the same policy blocks rolldown's native binding (`rolldown-binding.win32-x64-msvc.node`, persistent across retries), so `vite build`, `vite dev` and `vitest` cannot run natively on this machine; ESLint and `tsc` (pure JS) run natively. Choice: run Vite/Vitest in a `node:24-slim` container (README commands); the production build already runs in the Dockerfile's Linux stage. The Vite proxy target is overridable via `SENTINEL_API_PROXY` for the containerized dev server. Alternative not taken without approval: adding rolldown's WASI fallback package as a dependency. Consequence: dev loop is slower; CI/Docker unaffected.

## D-006 TypeScript 6.0 + ESLint instead of the template's TypeScript 7 + oxlint (Phase 0)
Context: `create-vite` now scaffolds TypeScript 7 and oxlint. CLAUDE.md requires ESLint and strict `tsc`; typescript-eslint 8.75 supports `typescript >=4.8.4 <6.1.0`. Choice: pin `typescript ~6.0` (6.0.3), use ESLint 10 + typescript-eslint `strict` + react-hooks + react-refresh, `"strict": true` set explicitly. Consequence: revisit TS 7 once typescript-eslint supports it.

## D-007 Test browser: Microsoft Edge (Phase 0, human)
All browser work (Cesium spike, WebGL/network checks, UI checks, later Playwright with the `msedge` channel, screenshots) uses Microsoft Edge, where the Claude-in-Chrome extension is installed. Recorded version: **Microsoft Edge 158.0.4370.61** (Chromium 158.0.8127.108). If Edge is unreachable, visual checks are marked UNVERIFIED with manual steps.

## D-008 Synthetic anchor and altitude datum (Phase 0, human)
Anchor lon -20.0000, lat -30.0000 (open South Atlantic, labeled SYNTHETIC), ground ellipsoid height 50.0 m; ENU meters locally; `[lon, lat]` order; ellipsoid h = 50.0 + altitude_m. Replaces the proposed 12.0/45.0 so the scene cannot be mistaken for a real site.

## D-009 Alert policies and timezone (Phase 0, human)
CLAUDE.md §5 thresholds kept unchanged with the edge readings in `docs/ARCHITECTURE.md` §5. Property timezone Asia/Kolkata.

## D-010 Cesium feasibility (Phase 0) — PASS in Edge
Cesium 1.148.1, vite-plugin-static-copy 4.1.1 (needs `rename: { stripBase: 4 }`; v4 preserves directory structure by default), Vite 8.4.2. Token-free viewer (`baseLayer: false`, `EllipsoidTerrainProvider`, pickers off, `requestRenderMode`). Observed in Edge 158: WebGL2 context created, viewer init 169 ms, load event 1146 ms (local preview, warm Docker), extruded building + restricted polygon + drone point rendered at the synthetic anchor, all 29 resource requests to `localhost` only (no cesium.com / ion / tile hosts), no console errors (only a missing `favicon.ico`). Main chunk 4.2 MB (1.13 MB gzip) → lazy-load required. SVG fallback is still built first in Phase 4. Evidence: `artifacts/phase0/edge-cesium-spike.jpg`, spike source in `artifacts/phase0/cesium-spike-src/`.

## D-011 Public FlytBase stack alignment (Phase 0)
React + Vite + Cesium + TypeScript + Docker aligns with public evidence only: https://github.com/FlytBaseAILabs/flytbase-ahc-swe-qa-hackathon and https://cutshort.io/job/MEAN-MERN-Stack-Developer-Pune-Flytbase-2CDSlRoU . No claim about FlytBase's proprietary stack; no code reused.

## D-012 Session isolation strategy (Phase 0)
One SQLite file per viewer session (vs a shared DB with a session column). Simplest strong isolation; reset = drop the mission's rows in that file; bounded by session count/size limits. Consequence: cross-session analytics are out of scope.

## D-013 Held-out set frozen v1 (Phase 1 Step A, human sign-off 2026-12-09)
H1–H8 scenarios, `data/evaluation/heldout_labels.json` and `docs/HELDOUT_REVIEW.md` were signed off with no changes, before any perception or rule code existed. Hashes in `data/evaluation/MANIFEST.sha256` (verify: `sha256sum -c data/evaluation/MANIFEST.sha256`).
- labels file SHA-256: `b007a242232ba73b190040df56555c393cabd18a622a2ff65b3d21a99139ae63`
- MANIFEST.sha256 itself: `55e21ea40d8ad8d17f8e69ce0568958a9df7fea5131d67aad79955254cdfb149`
`.gitattributes` pins `*.json`, `*.jsonl`, `*.sha256` and `docs/HELDOUT_REVIEW.md` to LF so checkouts on Windows (`core.autocrlf=true`) keep the hashed bytes. Any later change must be disclosed and affected runs labelled exploratory.

## D-014 Policy interpretation: exit reports are not presence (human, 2026-12-09)
The first positive observation starts an episode (an observed entry counts as presence). An explicit exit report closes the episode but is **not** a presence observation and does not extend dwell (`observed_span_s`). Without an exit, an episode closes when no positive observation arrives within 45 s. Consequence: H2's first episode is 89 s (no alert), not 120 s.

## D-015 Policy interpretation: simultaneous similar vehicles are not a repeat visit (human, 2026-12-09)
`repeat_vehicle_visit` counts *sequential* distinct entry episodes with matching attributes on the same local day. Episodes that overlap in time are different vehicles, never a repeat visit, and are not merged. Documented by dev scenario D2 (two white vans enter together) with the expectation in `data/evaluation/dev_expectations.json`; enforced by a Phase 2 rule test.

## D-016 Telemetry is its own time-ordered stream; separate counters (human, 2026-12-09)
Telemetry samples are ingested as their own events in event-time order (also while docked, when no frames arrive); a frame links to the nearest already-ingested sample within ±10 s. Frames and telemetry samples are counted separately everywhere (DB, API, later UI); the replay watermark is defined in `docs/ARCHITECTURE.md` §8.

## D-017 Containerized dev loop and checks (Phase 1, human)
`docker compose -f compose.dev.yaml up` runs the API (`ghcr.io/astral-sh/uv:python3.11-bookworm-slim`, `uv sync --frozen`, uvicorn `--reload`, polling watcher) on host port 8010 and Vite (node:24-slim) on 5173, proxying `/api` to `http://api:8000`. `scripts/check.sh` runs ruff, pytest, ESLint, tsc, Vitest and the production build inside those containers. Avoids the host's App Control blocks and matches the Linux image. The native `.pydeps` route stays as a fast fallback for pytest/ruff.

## D-018 Phase 1 implementation choices
- **tzdata dependency:** Windows has no system IANA database and slim images may not either; `tzdata` makes `Asia/Kolkata` resolve identically everywhere.
- **Scenario format:** compact JSON specs (patrol windows, key frames, step-hold battery, telemetry gaps, delivery anomalies) expanded by a seeded simulator; filler frames chosen by `random.Random(seed)`. Byte-identical output per spec (tested).
- **Atomicity:** a replay step is one `BEGIN IMMEDIATE` transaction including cursor/revision; Phase 2 adds derived records inside the same transaction.
- **Search:** FTS5 is available in this SQLite build (checked by a test), but keyword search uses bounded, escaped `LIKE`; structured time/status queries use `ix_frames_time` / `ix_frames_status_time` (`EXPLAIN QUERY PLAN` tested). FTS5 is revisited only if Experiment B shows a need.
- **Renderer:** plain boxes-and-labels schematic (approved cut a), 960×540 PNG, ~20–40 ms per frame; disk cache keyed by scenario/property version/renderer version/frame, bounded file count. The image label is ASCII "SIMULATED - NOT CAMERA FOOTAGE" because Pillow's bundled font lacks the em dash. The image route is deferred to Phase 2 (approved cut b).
- **Ruff:** E501 ignored because `ruff format` owns line length (ruff's documented recommendation); two security findings carry reasoned `noqa` (fixed column mapping in SQL; seeded simulation RNG).

## D-019 Held-out discipline and the frozen-policy gate (human, Phase 2)
Rules and the perception lexicon are developed and tuned on dev scenarios D1–D8 only; the held-out files were not opened in Phase 2 (rule semantics were taken from ARCHITECTURE §5, EVALUATION and D-013–D-016). The held-out set runs once, in Phase 5, after the rules are frozen; the freeze is recorded as the git SHA plus `policy_hash()`, a SHA-256 over every `Policy` field (all thresholds, restricted hours, gap limits, text-zone rule list, repeat-visit attributes), the full rule table (IDs, severities, recommendations), the property ID/version and its restricted zones. `python -m sentinel.evaluation --split heldout` exits 2 unless `--frozen-policy` matches. Any rule or threshold change after the first held-out run makes that run exploratory and is disclosed. Phase 2 hash: `81aaf1171bb8c5d0…` (full value in `artifacts/evaluation/phase2_dev_run.json`); it will change if rules change before the Phase 5 freeze.

## D-020 Object zone sourcing (human, Phase 2)
An observation's zone is the zone named in the frame text (`zone_source=text`). Only when the text names none does it fall back to the drone's telemetry zone, tagged `zone_source=telemetry`, for display and search only. `night_loitering` and `restricted_entry` require a text-named zone (configured in `Policy.text_zone_rules`; tested). No dev scenario needed the fallback to fire a rule. Alternative rejected: using the drone's zone as the object's zone — drone coordinates are not object coordinates.

## D-021 Phase 2 implementation choices
- **Policy rename:** `demo-1` → `policy-v1` everywhere except the two frozen held-out files (`heldout_labels.json`, `HELDOUT_REVIEW.md`), which still say `demo-1`. Editing them would break `MANIFEST.sha256` and the freeze; `demo-1` and `policy-v1` name the same policy. My Phase 2 plan wrongly stated the labels did not contain the policy string; raised in the Phase 2 report for a human decision (keep as alias, or re-freeze v2 with the new string).
- **Episodes = tracks:** one track row per continuous episode; `events` holds the episode (`presence`/`visit`) plus observed `entry`/`exit`. Distinct visits = `visit` episodes, never frame counts.
- **Conservative association:** most-recent compatible active track; one observation per track per frame; ambiguity flagged, not resolved. A generic "vehicle" may attach to a typed vehicle track (flagged ambiguous when > 1 candidate).
- **Repeat visits:** keyed per new episode (dedup key mission/rule/episode, as in ARCHITECTURE §5); requires identical stated colour/make/model (strict equality, at least one attribute), never identity.
- **Battery escalation:** a separate `battery_critical` alert linked by the same `incident:<n>` key (the "linked transition" option); both resolve on recovery > 20 %.
- **Telemetry interruption:** detected as event time advances: at a frame (open, then resolved by the next sample) or, if no frame fell inside the gap, when telemetry resumes (recorded already resolved). Consequence: D4 now has two resolved interruption alerts (85 s and 90 s gaps from its rejected/stale/missing samples), recorded in `dev_expectations.json`.
- **Alert IDs:** `AL-` + first 16 hex of SHA-256(mission|rule|incident key); `UNIQUE(mission, rule, incident_key)` + `INSERT OR IGNORE` make re-runs and retries idempotent.
- **Sink:** `LocalLogSink` (log line + bounded in-memory list); a failure sets `dispatch_status=failed` and stores the exception type in `dispatches`; failed deliveries are not retried automatically.
- **Replay idempotency:** last 100 responses per mission kept in `replay_requests` (stored in the same transaction as the step).
- **Origin check:** same origin or `SENTINEL_ALLOWED_ORIGINS` (default the Vite dev origin); missing Origin allowed (non-browser clients; cookie is SameSite=Lax and bodies are JSON).
- **Image route:** renders only frames already ingested in the caller's session; disk cache shared across sessions because a frame image is a pure function of (scenario, property version, renderer version, frame) — immutable synthetic assets only.
- **Evaluation harness location:** `sentinel/evaluation.py` (CLAUDE.md layout) is exempt from the label-isolation test; a new test fails if any runtime module imports it.
- **Not done:** frontend TypeScript DTOs for the new routes (Phase 4 builds the client against OpenAPI); FTS5 still unused.

## D-022 Paper check of telemetry_interruption against H7 (human-requested, before Phase 3; held-out NOT run)
**Disclosure:** at the human's request I read H7's frozen label entry (`heldout_labels.json`, H7 only, plus `matching` and `episode_semantics`) and the timing fields of `H7_*.json` (start/end, cadence, patrol windows, telemetry_missing, battery steps; frame texts not read). No code was run on held-out data and nothing was changed.
**Hand trace:** telemetry every 30 s except 09:24:00–09:26:00 missing; last valid sample 09:23:30; filler frames continue (patrol 09:19–09:30). Frame 09:24:30: gap 60 s, not > 60 → no alert. Frame 09:25:00: gap 90 s → `telemetry_interruption` opens, event time 09:25:00. Sample 09:26:30 resolves it; the detect-on-resume path cannot fire because the incident is already open. Docked 09:11–09:19 still produces telemetry (D-016), so no gap there.
**Result: agrees.** Label: fire frame `H7-1203-092500`, window 09:24:30–09:25:30. Battery incidents traced the same way also land in their windows (09:05:00 low, closes 09:11:30 at 22 %; 09:22:00 relapse; no alert during the gap because unknown battery is not recovery).
**Disclosed findings (not fixed, rule and labels unchanged):**
1. Battery alerts cite telemetry samples as evidence; H7's labels list frames (`evidence_frames`). Matching (label `matching.key`) does not use evidence, so counts are unaffected, but an evidence-overlap comparison would differ.
2. The label matching key is (scenario, rule, **zone**, episode/incident) plus 30 s tolerance; the Phase 2 scorer matches on scenario, rule and time only. Zone must be added to the scorer before the Phase 5 freeze (scorer change, not a rule change).
3. The detect-on-resume behaviour (D-021) is not exercised by H7; it is exercised only by dev D4.


## D-023 Found-and-fixed defect: repeat_vehicle_visit counted overlapping episodes (Phase 3, dev only)
**Found:** while writing the Experiment D question set from D7's stored records. D7's alert said "3 distinct, non-overlapping observed entry episodes of a silver car", but two of the three were the sedans entering together at 13:01 (tracks T0001/T0002, overlapping spans), which D-015 says are not repeat visits of each other. The rule counted every earlier closed matching track, so overlapping episodes inflated the count and the evidence listed frame `D7-1208-130100` twice. The alert still fired at the right time only because the threshold (2) was met either way.
**Fix:** `rules.entry_occasions` groups earlier closed episodes whose spans overlap into one entry occasion; the rule counts occasions. Rationale now reads "2 sequential, non-overlapping observed entry occasions … 1 earlier occasion(s) had several matching vehicles entering together; each such occasion counts once." Evidence lists each entry frame once. Tests: D7 alert count, firing time, wording and evidence; two vehicles entering together with no later entry raise nothing.
**Effect (dev only, measured):** no change in alert count or firing time. Dev run stateful 12 TP / 0 FP / 0 FN and stateless 12 / 35 / 0, identical event times to `phase2_dev_run.json`. Effect on a case where only overlapping episodes precede the new entry (e.g. two together + one later with a threshold of 3): now one occasion fewer, so such a case would no longer fire. Held-out data was not looked at or run.
**Disclosed limitation of the freeze gate:** `policy_hash()` is unchanged (`81aaf1171bb8c5d0…`) because it covers thresholds and rule configuration, not rule code. Proposal for Phase 5: record the git commit SHA of `sentinel/` alongside the policy hash when freezing, so a code change after the freeze is visible.

## D-024 Analyst runtime: providers, caps, spend ledger, fallback (Phase 3, approved plan + addendum)
- **Providers:** Anthropic (default at the time; superseded by D-025) and Groq (optional) behind one `Provider` interface, chosen by `LLM_PROVIDER` once per process. Official SDKs pinned and locked: `anthropic==2.18.0`, `groq==1.7.0` (human-approved). Alternatives: raw HTTP (rejected: hand-written error mapping), SDK Tool Runner (rejected: hides per-call caps, scope injection and the ledger). A provider failure is answered by the deterministic path with a `fallback_reason`; it is never retried on the other provider.
- **Groq parameters verified** against https://console.groq.com/docs/api-reference, /docs/tool-use and /docs/reasoning (2026-12-09) and the installed SDK signature: `max_completion_tokens` (`max_tokens` deprecated), `tools[{type: function, function{name, description, parameters}}]`, `tool_choice="auto"`, `parallel_tool_calls=False` (gpt-oss has no parallel tool use), `reasoning_effort="low"` (gpt-oss: low/medium/high), `include_reasoning=False` (`reasoning_format` unsupported on gpt-oss), results as `{role: tool, tool_call_id, name, content}`, usage `prompt_tokens`/`completion_tokens`. Allowed models: `openai/gpt-oss-120b`, `openai/gpt-oss-20b` (production, tool-capable, publicly priced). Not verified: the full `finish_reason` value list (only `stop` is shown); unknown values with tool calls are treated as tool use, otherwise as invalid output.
- **Prices in config** (`sentinel/config.py:PRICES`), verified 2026-12-09: Haiku 5.5 $0.10/$0.50 per MTok up to 100K prompt tokens, $0.50/$2.50 above (Anthropic pricing page); gpt-oss-120b $0.33/$0.71, gpt-oss-20b $0.17/$0.36 (Groq models page). Spend = actual usage tokens × price, recorded after every provider round; a model without a verified price cannot run in LLM mode.
- **Caps (approved):** app-wide estimated spend cap from `LLM_SPEND_CAP_USD` (approved $1.00); LLM mode is OFF when it is unset or 0, locally and hosted. Per session 15 analyst queries + 3 LLM summaries (attempts counted, not cleared by reset). ≤ 2 provider calls in flight per process; over that the request is answered immediately by the deterministic path with `fallback_reason=busy`, never queued. The cap is checked before each round, so one in-progress query can overshoot it by at most one round (≈ $0.003 typical on Haiku).
- **Ledger is ephemeral on Render:** `llm_ledger.sqlite` lives in the app data directory, which a Render free instance loses on restart/redeploy, so the app-wide cap resets with the instance. The provider console spend limits (human: $5 on Anthropic) are the real backstop.
- **Groq rate limits:** Groq's docs list 30 RPM / 1K RPD / 8K TPM / 200K TPD for gpt-oss (plan tab unconfirmed). A query with tool results can exceed 8K tokens per minute, so Groq may often return 429; that is mapped to `rate_limited` with Groq's `retry-after` and answered deterministically. Context is not shrunk per provider; compact tool outputs apply to both providers.
- **Not done:** prompt caching (prefix ≈ 2.3K tokens estimated, likely below the minimum cacheable size); streaming; LLM perception.

## D-025 Groq is the default live provider; Anthropic kept but unverified (human, after Phase 3 review)
- **Decision (human):** `LLM_PROVIDER` defaults to `groq` (config, `.env.example`, README). The Anthropic adapter stays in the code as an optional provider, marked **UNVERIFIED**: its one smoke test returned `provider_error` with an unknown cause (`artifacts/evaluation/phase3_smoke_anthropic.json`). No further Anthropic calls are made. Alternatives: keep Anthropic as default and debug it (rejected by the human: more billed calls with an unknown cause); remove the adapter (rejected: it costs nothing to keep and is covered by fake-provider tests).
- **UI label contract (Phase 4 renders it from the existing response fields):** `mode="llm"` → `AI: Groq` (or `AI: Anthropic`, from `provider`; the model ID is never shown); `mode="deterministic"` → `Deterministic (no LLM): <reason>`, where `<reason>` is `fallback_reason` (for example `llm_disabled`, `rate_limited`, `provider_error`). A fallback is never labelled AI.
- **Groq request re-verified (2026-12-09) before the smoke test** against https://console.groq.com/docs/api-reference (Create chat completion), https://console.groq.com/docs/reasoning and https://console.groq.com/docs/model/openai/gpt-oss-120b. What the adapter sends and what the docs say:
  - `max_completion_tokens=2048`: the output cap; `max_tokens` is "Deprecated in favor of `max_completion_tokens`". Model max output 65,536; context 131,072.
  - `tools=[{type: "function", function: {name, description, parameters}}]`, `tool_choice="auto"`: documented; "only functions are supported", max 128.
  - `parallel_tool_calls=False`: documented boolean, default true. We send False so at most one tool call per round is expected (our loop handles several anyway).
  - `reasoning_effort="low"`: the API reference says gpt-oss supports "'low', 'medium', or 'high'" (default medium) and other values are rejected with 400. The reasoning page's configuration table lists the default as `default`; the two pages disagree on the default only, which we do not rely on.
  - `include_reasoning=False`: documented; excludes `message.reasoning`. Mutually exclusive with `reasoning_format`, which we do not send ("not supported" on gpt-oss).
  - Not documented: the full `finish_reason` list (only `stop` appears). Handling unchanged from D-024.
- **Price re-checked:** https://groq.com/pricing shows no per-model prices (marketing page only). The model page https://console.groq.com/docs/model/openai/gpt-oss-120b lists input $0.33, cached input $0.17, output $0.71 per 1M tokens; this matches `PRICES` in config (cached input is not used: we do not rely on caching, so spend is not underestimated).
- **Groq smoke test result:** 1 approved call, 2026-12-09 10:10 UTC, `artifacts/evaluation/phase3_smoke_groq.json`: question "How many distinct visits did the blue Ford F150 make, and when?" on D2 (full replay), limits 4 rounds / 2048 `max_completion_tokens` per round. Result: `mode=llm`, `provider=groq`, no `fallback_reason`; 2 rounds, 1 tool call; **3,261 input / 352 output tokens** (provider usage fields); estimated cost $0.001326 (config prices); latency 4,982 ms (under the 5 s target, measured on this laptop over home internet, n=1); citation check: cited E0001, E0005, both retrieved this turn, 0 removed, not truncated. Manual check against stored D2 events: count (2) and both windows (11:59:00–12:03:00, 14:02:00–14:03:30) correct; E0001/E0005 are the visit events. Shortfall vs Q01's expected facts: the answer does not state that matching attributes leave identity unverified, and cites visit events rather than the entry frames/events. Single unscored call (n=1); not an accuracy figure. **Live-LLM gate: PASS for Groq** (one call, one question); Anthropic UNVERIFIED.

## D-026 Phase 4 console implementation choices (approved plan)
- **DTOs:** generated from FastAPI's OpenAPI schema (`scripts/export_openapi.py` → `frontend/openapi.json` → `openapi-typescript` → `src/lib/api/schema.d.ts`); `check.sh` fails on drift. `openapi-typescript` 7.13 declares a TypeScript 5 peer; a scoped npm `overrides` entry pins it to the project's TypeScript 6 (no global `--legacy-peer-deps`). Generation and typecheck pass.
- **Routing:** ~40 lines of history routing for four views plus `?m=<mission>` (no router dependency). Deep links are served by the existing SPA fallback.
- **Server vs UI state:** TanStack Query owns all server data under mission-scoped keys; Zustand holds view, cursor, play/speed, drawer, map mode, focus zone and the replay epoch. The analyst conversation display is UI state (there is no endpoint to read turns back).
- **Replay protocol:** one replay request at a time; each carries the expected revision; responses from an older epoch (reset or mission change) or an older revision are dropped; a 409 adopts the snapshot the server attaches. Reset: stop play, new epoch, await any in-flight step, reset with the server's current revision, write the snapshot in place, drop frame details, `resetQueries` for derived data. `removeQueries` was rejected after it left mounted views on stale data (bug found by Playwright).
- **Inspection cursor:** an index into the time-ordered frame index (`/frames?limit=1&offset=i`); `/spatial?at=` uses the viewed frame's time, so the trail and incident markers never show the future. Scrubbing never re-ingests.
- **Reasoning label:** `/api/health` now returns `reasoning_mode`, `reasoning_provider`, `reasoning_reason` (startup gates only; no model ID, no provider call). Each answer still shows its own mode (D-025 contract).
- **Summary on demand:** the summary is generated by a button, not on page load, because in LLM mode it is a billed call.
- **Dev compose defaults to LLM off** (`LLM_SPEND_CAP_USD=${SENTINEL_DEV_LLM_CAP:-0}`) so development and Playwright never make billed calls.
- **Keyword search semantics unchanged:** keyword matches the raw description text only (D2 texts say "Ford F150", not "truck"). The Explorer says so and offers the extracted-object filter in one click. Changing the backend keyword semantics was rejected: the analyst tools and Experiment B depend on it.
- **Model output is rendered as plain text**, never HTML; Markdown tables from the LLM therefore show as raw text (known cosmetic limitation).
- **Cesium:** D-010 configuration; native Entity API; one viewer per mount, destroyed on unmount; stable entity IDs; incident markers at zone centroids only; `scene.renderError`, constructor failure and chunk-load failure all switch to the SVG view with a notice and disable the 3D tab. Default map mode is 2D; 3D is opened explicitly.
- **Render (verified 2026-12-09 from render.com/docs/free, /build-pipeline, /web-services, /docker, /configure-environment-variables):** free web services spin down after 15 min without traffic and take "about one minute" to spin up; 750 free instance hours per workspace per month; ephemeral filesystem (lost on redeploy, restart or spin-down) and no persistent disks; free instance 0.1 CPU / 512 MB RAM; `PORT` defaults to 10000 (our image binds `$PORT`); builds time out after 120 min and hobby workspaces build on the Starter tier (2 CPU / 8 GB RAM, 16 GB disk); private repos the connected account can access are deployable; dashboard env vars are also passed to Docker builds as build arguments. Free-plan build minutes are not stated on the build-pipeline page. **Cesium build risk: low** — the image's Node build stage (Vite + Cesium copy) completes locally in seconds and Render's build tier has 8 GB; the runtime container idles at ~41 MiB (512 MB limit). Our Dockerfile declares no `ARG`, so dashboard secrets passed as build args are not written into image layers. Consequences: the spend ledger and sessions reset on spin-down; the first request after idle waits ~1 min.


## D-027 Fake key fixture stays in history; no rewrite (human, after the first push)
**Context:** the pre-push secrets check found the Anthropic key prefix (s-k-dash-a-n-t) in 29 file revisions, all in `tests/test_api_shell.py`, introduced by commit `4003614` (Phase 0). It is a fake fixture value (that prefix + "test-value") used by the test asserting that `Settings` never shows keys in its repr. It is not a real key and was never valid. No Groq key prefix (g-s-k-underscore) match; no `.env`, `*.db` or `*.sqlite` file was ever committed.
**Decision:** the human pushed `master` (`70f88df`) to the private origin with that fixture in it. History is not rewritten: the commits are already on the remote, a rewrite would need a force-push, and every SHA recorded in these docs would change, for no security gain (the string is not a credential). A later commit replaces the fixture with `not-a-real-key` so current files no longer contain the prefix; the test's intent (repr hides both keys) is unchanged.
**Consequence:** a history search for that prefix still matches `4003614` and its descendants up to the replacement commit; that match is this documented fake value.

## D-028 Held-out loader written from label structure only; guarded held-out run (human, Phase 5)
**Context:** `--split heldout` had no label loader. Writing one needs the label format, but label values must stay unread before the single held-out run.
**Decision (human, option a):** `scripts/label_structure.py` printed only key names and value types of `heldout_labels.json`: no values, no counts, ID-like keys masked (anything with a digit, `-`, `:` or space, or equal to a rule/zone ID), empty-list markers hidden. The file was not opened by any other route. The loader (`load_heldout_truths`) was written from that structure and tested against a made-up fixture (`tests/fixtures/heldout_labels_synthetic.json`, not derived from the real labels). It was written **before the freeze**, so the freeze's `sentinel/` tree hash covers it.
- Truth = (scenario, rule_id, zone) with the label's inclusive `fire_window`; `at` = window centre (used only for tie-breaking and delay). Dev keeps the ±30 s tolerance.
- The loader refuses (value-free messages) if the label policy is not policy-v1 or its `demo-1` alias (D-021), the declared matching key lacks `rule_id`/`zone`, scenarios differ from the files, a window is inverted, or an object-rule alert has no zone. A value-free validation on the real labels printed only `labels: ok` and `manifest: ok`.
- `--split heldout` refuses unless: `--frozen-policy` equals `policy_hash()`; `artifacts/evaluation/freeze.json` exists and is committed; the working tree is clean; `git rev-parse HEAD:sentinel` and `policy_hash()` equal the values in freeze.json; every `MANIFEST.sha256` entry matches. One test per refusal.
**Consequence:** any later change to the loader, scorer or rules changes the tree hash and blocks the guarded run; a re-run after such a change is labelled exploratory.

## D-029 Erratum: freeze.json's scorer wording is loose; the frozen code is authoritative
`artifacts/evaluation/freeze.json` (commit `02591c1`) says the one-to-one matching is "greedy, closest to window centre first". Accurate description of the frozen code (`sentinel/` tree `cbe3e27`): predictions are processed earliest first, and each takes the closest unused expected alert with the same (scenario, rule_id, zone) inside its inclusive window. The frozen file is not edited; EVALUATION.md carries the accurate wording.

## D-030 Limitation found after the held-out run: baseline telemetry read is capped at 1,000 samples
The stateless baseline reads telemetry with `Repository.telemetry_until(mid, None, 1000)`, which returns at most the latest 1,000 samples (the repository caps every call at 1,000). H8 has 1,391 samples; the baseline missed 391 (12:55–16:10) and produced 29 spurious `telemetry_interruption` FPs. Verified by direct SQL: with full telemetry the baseline makes 0 such predictions in H8 and none of the hidden samples is low battery. **Not fixed** (human rule after the freeze: no rule, scorer, loader or harness change; report as a limitation). The official result stays as run; an analytic adjusted figure is reported separately and labelled. A corrected baseline re-run would need human approval and would be labelled exploratory. Dev runs and the stateful system are unaffected.

## D-031 Table 2 questions are AI-drafted, not owner-written (human, Phase 5)
- **Decision (human):** instead of the human writing fresh Experiment D questions (Phase 5 plan), the human supplied 9 questions drafted by an AI assistant and told Claude to create `data/evaluation/analyst_questions_user.json` verbatim, assign dev scenarios from stored data, commit before any run, and write expected facts in a separate file committed before the run.
- **Changes allowed and used:** none. U09's vehicle noun kept ("truck": D5 has no vehicle to substitute and negates a delivery truck); U07's clock times kept (D4 lies inside 10:00–10:10).
- **Consequence:** Table 2 tests unseen phrasing but is only partly independent (the scenario/expected-fact author had read `agent.py`) and is scored by the same agent. Disclosed in EVALUATION.md.

## D-032 Experiment E: a second, paced attempt after a provider rate limit (Claude, Phase 5)
- **Context:** attempt 1 was throttled by Groq (`rate_limited`) from Q03; 27/29 answers were deterministic fallbacks, so it measured nothing about LLM mode.
- **Alternatives:** stop and report LLM mode as unmeasured; re-run only the failed questions (would mix two runs in one table); re-run everything paced.
- **Choice:** keep attempt 1's raw output committed and unscored; run all 29 questions again with `--pace-s 60`, under what remained of the same $1.00 cap; score only attempt 2. No prompt, rule or `sentinel/` change; expected facts unchanged.
- **Consequence:** two billed attempts (0.040081 USD total). Attempt 2 is one non-deterministic sample per question.

## D-033 Phase 6 is deploy-only; analyst/index fixes deferred to a proposed Phase 6b (human, Phase 6)
- **Decision (human):** Phase 6 changes no `sentinel/` code, so the deployed build (`80dc8b5`, tree `cbe3e27`) equals the evaluated build.
- **Reason:** F1 (Q15 false absence) and F2 (U03 contact-loss phrasing) would be derived from the evaluated questions; any improvement they show on those same questions is not evidence of generalisation.
- **Proposed Phase 6b (not started):** F1 Q15 broader lookup before stating absence; F2 contact-loss phrasings routed to the telemetry-gap intent; F3 `telemetry(mission_id, zone)` index; F4 Unicode-hyphen normalisation in the citation filter. Each changes `sentinel/`: the held-out Experiment A result stays the frozen run (`9909ad4`, tree `cbe3e27`), any later held-out run is labelled exploratory, and Tables 1–2/Experiment E stay as recorded (a re-run would be a new, labelled table evaluated on fresh questions).
- **Live build identity:** taken from the human's reading of the Render dashboard; the app does not report its commit (option A; no `/api/health` change).

## D-034 Self-hosted fonts: Public Sans and Barlow Semi Condensed (human-approved, Phase 7)
- **Packages (devDependencies, exact pins, installed with `--ignore-scripts`):** `@fontsource/public-sans@5.3.0` and `@fontsource/barlow-semi-condensed@5.3.0`, both published 2026-07-19. 5.3.1 was skipped because it was published 2026-12-06, less than 14 days ago.
- **Licence:** SIL OFL 1.1, as stated in each package's `package.json` ("license": "OFL-1.1") and in its LICENSE file ("Copyright 2015 The Public Sans Project Authors"; "Copyright 2017 The Barlow Project Authors").
- **`npm audit`:** 0 vulnerabilities in the project and no advisories for either package (2026-12-10).
- **Weights shipped:** Public Sans 400 and 600; Barlow Semi Condensed 600 only. Latin subset, woff2 only, declared by our own `@font-face` rules in `src/index.css`; the packages' CSS, which also references `.woff`, is not imported.
- **Sizes (Latin woff2, as built into `dist/assets` and served by the image):** Public Sans 400 = 14,632 B; Public Sans 600 = 14,592 B; Barlow Semi Condensed 600 = 22,984 B. **Total font weight added to dist: 52,208 B.**
- **Fallback:** `font-display: swap` with the stacks `system-ui, "Segoe UI", Roboto` (body) and `"Bahnschrift SemiCondensed", "Arial Narrow", system-ui` (headings). With every `.woff2` blocked, the app still renders and works (headless Chromium: `artifacts/phase7/slice1/dark-1440-6-fonts-blocked.png`).
- **Verified from the built image, not the source:** no external font or other third-party request; all three files return 200 with the exact byte sizes; Public Sans tabular figures work (tabular "1111" = "0000" = 40 px wide, proportional 24 vs 36 px). Evidence: `artifacts/phase7/slice1/checks.json`.
- **Open finding:** the image serves `.woff2` as `application/octet-stream`, not `font/woff2`. Python's `mimetypes` in the runtime image has no woff2 entry. Chromium loads the fonts regardless (`document.fonts.check` is true for all three), because MIME checks apply to scripts and styles, not fonts. Fixing it would need a `sentinel/` change or an OS package in the image, both outside the approved scope, so it is left for the human to decide.

## D-035 Plain-language mode labels and navigation names (Claude, Phase 7 design plan)
- **Change:** the D-025 label contract keeps its rules (AI only when the answer came from the model; never the model ID; a fallback is never labelled AI), with new wording. "AI analyst (Groq)"; "Rule-based answers (AI off)" for `llm_disabled`, `no_key` and model/provider not configured or supported; "Rule-based answers (AI budget used up)" for `spend_cap`; otherwise "Rule-based answer (AI unavailable: <reason in words>)". Reason codes no longer appear on screen.
- **Navigation:** Overview, Incidents, Search (was Frame Explorer), Analyst (was AI Analyst). The paths `/`, `/incidents`, `/frames` and `/analyst` are unchanged, so deep links and the smoke suite still work.

## D-036 Dev compose uses the `.env` spend cap, so Groq answers are on by default (human, Phase 7 follow-up)
- **Before:** `compose.dev.yaml` forced `LLM_SPEND_CAP_USD` to 0, so dev always gave rule-based answers.
- **Now:** dev uses `.env`'s `LLM_SPEND_CAP_USD`. With `LLM_PROVIDER=groq`, `GROQ_API_KEY` and `GROQ_MODEL` set, analyst questions and summaries call Groq; the server-side cap bounds spend.
- **Opt out for one run:** `SENTINEL_DEV_LLM_CAP=0 docker compose -f compose.dev.yaml up`.
- **Consequence:** using the dev console spends real Groq credit. `scripts/check.sh` passes `-e LLM_SPEND_CAP_USD=0` to every container, so Ruff, pytest, Vitest and the contract check make no model call. The dev-compose e2e profile would hit the Groq-enabled dev API, so the README says to run it with `SENTINEL_DEV_LLM_CAP=0`. This supersedes the D-026 note "dev compose defaults to LLM off".
- **Image runs:** they need `--env-file .env` to get the same behaviour; the production host reads its own environment variables.

## D-037 Full-patrol demo scenario D9 and rule icons on the map (human-approved plan, Phase 7 follow-up 2)
- **Problem:** the demo and default mission (D3) only ever showed the loitering alert. The other six rules existed, but only in D2, D5 and D6.
- **Choice:** a new dev scenario, D9, puts all seven rules into one 30-minute night patrol. It is the default mission and the Run demo scenario. It is a data file only, so the policy, the engine and the held-out data are unchanged.
- **Map markers:** each rule has a distinct icon on a disc in its severity colour, with a text label in the 2D view and in the button list. Severity is never shown by colour alone.
  - Zone alerts use the zone centroid ("approximate zone location").
  - Drone-health alerts have no zone. They are placed at the drone's last accepted position at or before the alert time ("drone position at alert"). That position comes from stored telemetry, so it is never invented.
  - An alert with an unknown zone, or with no earlier accepted position, gets no marker but is still in the incident list.
- **Rejected alternatives:**
  - Switching scenarios to see each alert hides the point of the demo.
  - Adding zones to health alerts in the backend would be a `sentinel/` change, which is out of scope.
- **Consequences:**
  - The dev evaluation run covers one more scenario.
  - `react-dom/server` renders the 3D billboard icons; it sits only in the lazy Cesium chunk.

## D-038 Analyst answers in natural language; readable rendering of model formatting (human request, Phase 7)
- **Problem:** Groq answers came back as Markdown, for example a bold title, a 7-column pipe table with raw rule and zone IDs, and an internal tool name in inline code. The UI printed this as plain text, so the table's pipes did not line up.
- **Prompt change (`sentinel/prompts.py`, human-requested; it supersedes the standing "no prompt change, no sentinel/ change" rule for this edit):** one paragraph was added before the summary paragraph. It asks the analyst to:
  - write plain, natural language for an operator;
  - use readable rule and zone names and local times;
  - avoid raw records, field names, JSON, code formatting, tables and tool names;
  - use a short bulleted list only when several items are relevant;
  - put supporting IDs in parentheses after each fact.

  The rest of the CLAUDE.md §6 template is unchanged, including grounding, the untrusted-data rule, uncertainty and "never invent". `CLAUDE.md` itself still shows the original template; this decision records the difference.
- **Rendering (`AnswerText.tsx`, `answer.ts`):** pipe tables, bullet and numbered lists, headings, `**bold**` and inline code become real elements. Tables scroll inside their own box, and short rows are padded so the cells line up. Only React elements are created; model text is never rendered as HTML. This is a defence in case the model still emits a table.
- **Consequences:**
  - The `sentinel/` tree hash changes from `cbe3e27`.
  - The Groq Experiment D/E scores in EVALUATION.md apply to the earlier prompt and are not re-scored here.
  - A real Groq answer under the new prompt is unverified until the human approves a billed call.
  - Deterministic (no-key) answers are unaffected, and their tests are unchanged.

## D-039 Clickable record IDs in analyst answers; look-alike dashes in IDs normalised (human request, Phase 7)
- **Found:** the Groq answers wrote IDs with U+2011 non-breaking hyphens (for example `AL‑d4a0…`). `ID_RE` matches only `-`, so `check_citations` saw no IDs. As a result:
  - the UI showed "No supporting records were retrieved";
  - cited IDs were not checked against this turn's retrievals at all, a grounding gap.
- **Fix (`sentinel/agent.py`):** look-alike dashes (U+2010–2015, U+2212, U+FE63, U+FF0D) are normalised to `-`, but only inside ID-shaped tokens and before the check. Prose dashes are untouched. A test was added to `tests/test_agent.py`.
- **Links:** IDs in the answer text become buttons only when they appear in the server's verified evidence. Alert IDs open the alert drawer and frame IDs open the frame drawer. Event, track and telemetry IDs stay text, because there is no drawer for them; they are still listed in the evidence chips. Unverified IDs are never linked.
- **Prompt (`sentinel/prompts.py`, human-requested):** one sentence extended. It asks for IDs exactly as the tools return them (plain hyphens): alert IDs when discussing alerts, frame IDs when the operator asks for evidence, records or frames.
- **Evaluation note:** Groq answers before this fix may have carried non-ASCII-hyphen IDs that the citation check could not see. Whether that affected the scored Experiment D/E Groq run (prompt tree `cbe3e27`) has not been re-checked here.
