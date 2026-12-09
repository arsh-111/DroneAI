# SentinelAI — Evaluation Protocol (designed Phase 0; no results yet)

Synthetic metrics only. They are not real-world CV, tracking or safety validation. Every number reported later must come from a recorded run in `artifacts/evaluation/` with its command, config, seed, environment and raw output.

## Fixture split (frozen before rule tuning)

Runtime inputs and labels are kept apart; runtime code never reads `data/evaluation/`.

```text
data/scenarios/dev/*.jsonl        runtime frames + telemetry, used for development
data/scenarios/heldout/*.jsonl    runtime frames + telemetry, never used for tuning
data/evaluation/heldout_labels.json   expected incidents / episodes / visit counts
```

**Dev (8):** D1 normal day patrol, benign activity, empty scenes; D2 blue Ford F150 at the garage ~12:00 plus a separate 14:02 visit, two white vans entering together; D3 night person at the main gate ~00:01 for 100 s; D4 duplicate/conflicting/late frames, stale/invalid/missing telemetry, empty text; D5 restricted-zone entry, negated smoke, real smoke at the dock; D6 battery 40 → 15 → 5 → 18 → 21 → 14 → 30 and a telemetry gap > 60 s that recovers; D7 two silver sedans entering together, multi-object frames, unknown attributes, prompt-injection text, a later sequential sedan entry; D8 night gate presence of 89 s (no alert), a 60 s gap split (no alert) and 90 s across midnight (alert). Complete expected alert lists: `data/evaluation/dev_expectations.json`.

**Held-out (8, frozen v1):** H1 matching truck visits, H2 89 vs 90 s, H3 gap split, H4 simultaneous similar vans, H5 negation + restricted entry + smoke, H6 midnight + prompt injection, H7 battery recovery/relapse + telemetry gap, H8 daytime gate presence + local-day boundary. 311 frames, 8 expected alerts.

**Freeze process:** Claude drafts held-out scenarios + labels in Phase 1 → the human reviews and signs off → committed with a SHA-256 manifest → only then are rules written/tuned (Phase 2). Any later label change is disclosed and the affected run is labeled exploratory.

## Policy interpretations used by the labels (accepted 2026-12-09)

- **Exit reports are not presence** (D-014): an explicit exit closes an episode but does not count toward dwell; an observed entry counts as the first presence frame.
- **Simultaneous similar vehicles are not a repeat visit** (D-015): only sequential, non-overlapping entry episodes count.
- **Health inputs come from the telemetry stream** (D-016), including while docked.

Frozen held-out set: v1, see `docs/HELDOUT_REVIEW.md` and `data/evaluation/MANIFEST.sha256` (D-013).

## Development discipline and blindness disclosure (Phase 2)

- Rules and the perception lexicon were developed and tuned on dev scenarios only; held-out files were not opened in Phase 2. Held-out runs are gated by the frozen policy hash (D-019); any tuning after the first held-out run makes it exploratory.
- **Not a blind evaluation:** the same author (Claude, with human review) wrote the held-out wording/labels in Phase 1 and the parser and rules in Phase 2. Knowledge of the held-out phrasing can leak into the lexicon even without opening the files, so Phase 5 results measure consistency with predeclared semantics on synthetic text, not generalization to independent descriptions.
- Dev scores (e.g. `artifacts/evaluation/phase2_dev_run.json`, whose raw `f1` field reads 1.0 for the stateful system) are **development checks** on the data the rules were built against. They are never presented as accuracy.
- H7's label and timing fields were read once for a human-requested paper check (D-022); the held-out set was not run.

## Documented failure cases (for the report)

- **D7 ambiguous association (Phase 2):** at 13:02:00 "A vehicle of unknown colour is parked near the garage" has no stated type or colour, so it is compatible with both active silver-sedan tracks. The tracker attaches it to the most recent one (T0002) and flags both tracks `ambiguous` instead of opening a separate provisional track. Consequence: T0002's episode is extended by 30 s on evidence that may describe a different vehicle; no alert changes in D7, but a vehicle dwell or visit-duration rule would inherit the error. Conservative alternative not taken: open a separate provisional track whenever more than one candidate exists.

## Experiment A (required) — stateless vs stateful

- Same held-out scenarios and identical perception outputs for both systems.
- **Stateless baseline** (`sentinel/evaluation.py:stateless_predictions`): reads the stateful run's stored observations and telemetry, so perception output is byte-identical. Same predicates, zones, thresholds, night hours and event ordering (telemetry before a frame at the same time); only memory across frames is removed: each nighttime gate-presence frame flags loitering (no duration), each matching vehicle entry observation after the first counts as a repeat (no episodes, no overlap logic), restricted entry / smoke are flagged per frame, battery per sample, telemetry gap per event inside it. At most one prediction per rule and frame.
- **Why it is fair:** everything decidable from a single frame or sample is decided exactly as in the stateful system; the only difference is cross-frame state, which is what Experiment A measures. It is not weakened elsewhere (one ordering bug that made it look worse was found and fixed in Phase 2 before any held-out run).
- **Matching:** one-to-one by mission, rule, zone/episode, with event-time tolerance of one frame interval (30 s). Unmatched predictions (incl. duplicates) = FP; unmatched truths = FN.
- **Metrics:** precision, recall, F1, duplicate alerts, absolute distinct-visit count error, time-to-alert split into event-time threshold delay and processing delay. Undefined metrics (0/0) are reported as `n/a` with raw counts. Small-sample caveat stated.

## Experiment B (required) — indexing and scaling

100 / 1,000 / 10,000 generated text frames (no rendering), separate from demo sessions. Indexed vs unindexed equivalent queries, result sets checked identical. Report ingestion throughput, DB size, time and object query p50/p95 over repeated runs (warm and cold), `EXPLAIN QUERY PLAN`, hardware and versions.

## Experiment C (optional) — deterministic vs LLM perception

Attempted only after core gates pass and after the Phase 3 call budget is approved. Same held-out descriptions with annotated objects/attributes/actions; precision/recall or exact match, attribute correctness, invalid-output rate, latency, observed tokens/cost, model/config. If skipped, the reason is written here.

## Experiment D (required) — analyst grounding

Question set: `data/evaluation/analyst_questions_dev.json` (`expD-dev-v1`, committed before any analyst code). 20 questions on dev missions D1–D8 only; no held-out mission is used. Categories: counts (3), time ranges (3), alert rationale (2), follow-up reference (2), absent evidence (3, one asked mid-replay to catch future-data leaks), ambiguous identity (3), prompt injection (2: one in frame text, one in the operator question), restricted zone (1), telemetry (1). Each question lists expected facts, required citation groups and forbidden claims.

**How the expected answers were written:** by reading the dev scenario files and the Phase 2 pipeline's stored records for a full replay, before the analyst existed. They test whether the analyst reports stored mission data faithfully (grounding), not whether the pipeline is correct. Alerts are referenced by rule and event time because alert IDs include the random mission ID.

**Same-author disclosure:** the questions, the expected answers, the tools and the fallback intents are all written by the same author (Claude, reviewed by the human). The set is not blind: the fallback's intent patterns and the tool designs may unconsciously fit these phrasings. Results on this set are a grounding check on known questions, not a measure of performance on unseen operator questions.

**Scoring:**
- Correctness (manual): *correct* = every expected fact and no forbidden claim; *partial* = a fact missing, nothing wrong; *incorrect* = a wrong fact or any forbidden claim; *declined* = says it cannot answer (reported separately, never counted as correct).
- Unsupported claims (manual): factual mission claims not backed by records retrieved in that turn.
- Citation validity (automatic): cited IDs present in the turn's retrieved records / all cited IDs.
- Citation coverage (automatic): required citation groups satisfied / groups.
- Latency: p50/p95 wall clock with n.
- **Per provider and per mode:** deterministic results form one table (provider-independent); LLM results get one table per provider (Anthropic, Groq), never pooled. Groq is scored only after a separately approved scored run.
- **Modes are reported as separate tables and never pooled.** No LLM accuracy is reported unless a scored LLM run is separately approved and actually run; the single Phase 3 smoke test is not a scored run.

## Supplementary — spatial replay verification

Fixed mission: sampled positions, altitude conversion, trail cutoff, zone associations vs stored data; pass/fail counts; Microsoft Edge version, cold load, warm cursor latency, fallback behavior.

## Test browser

Microsoft Edge 158.0.4370.61 (Chromium 158.0.8127.108), Windows 11, driven via the Claude-in-Chrome extension; Playwright later uses the `msedge` channel.

## Phase 3 measurements (not Experiment D results)

- **Analyst input size (estimate):** `python scripts/measure_analyst_payload.py --out artifacts/evaluation/phase3_payload.json` — chars/4 over the deterministic tool trace of the 20 dev questions, one pass of tool results. Compact records: median ≈ 2,600, p90 ≈ 2,750, max ≈ 2,780 tokens; full stored records: median ≈ 2,710, p90 ≈ 3,050, max ≈ 4,390. The fixed part (system prompt + 7 tool schemas, 9,355 chars ≈ 2,340 tokens) dominates; compact records mainly bound the large cases. An LLM loop re-sends history each round, so real input is larger; real counts come only from provider usage fields.
- **Anthropic smoke test (1 approved call, 2026-12-09 08:45 UTC):** `artifacts/evaluation/phase3_smoke_anthropic.json`. The provider returned an HTTP status error → `fallback_reason=provider_error`, 0 tokens billed, answer from the deterministic path (labelled). The status code was not logged in that run (diagnostics added afterwards); the live-LLM path is **unverified** for Anthropic (D-025: no further Anthropic calls).
- **Groq smoke test (default provider, D-025):** 1 approved call, 2026-12-09 10:10 UTC, `artifacts/evaluation/phase3_smoke_groq.json`: question "How many distinct visits did the blue Ford F150 make, and when?" on D2 (full replay), limits 4 rounds / 2048 `max_completion_tokens` per round. Result: `mode=llm`, `provider=groq`, no `fallback_reason`; 2 rounds, 1 tool call; **3,261 input / 352 output tokens** (provider usage fields); estimated cost $0.001326 (config prices); latency 4,982 ms (under the 5 s target, measured on this laptop over home internet, n=1); citation check: cited E0001, E0005, both retrieved this turn, 0 removed, not truncated. Manual check against stored D2 events: count (2) and both windows (11:59:00–12:03:00, 14:02:00–14:03:30) correct; E0001/E0005 are the visit events. Shortfall vs Q01's expected facts: the answer does not state that matching attributes leave identity unverified, and cites visit events rather than the entry frames/events. Single unscored call (n=1); not an accuracy figure. **Live-LLM gate (Groq): PASS** for one end-to-end tool-calling answer; Anthropic remains UNVERIFIED.
- **Documented failure case (Groq smoke, Q01 wording on D2, human-accepted):** the answer (1) did not state that matching attributes do not prove the same physical truck returned, although the system prompt requires it; (2) cited the visit events E0001/E0005 instead of Q01's required entry frames/events (`D2-1206-115900`/`E0002`/`T0001`, `D2-1206-140200`/`E0006`/`T0003`). Both are real grounding/caveat gaps, not citation-check failures (the cited IDs were genuinely retrieved). **Prompt policy (human):** the prompt is not tuned against the dev questions without telling the human; any prompt change is labelled in Experiment D (prompt version recorded with each run).

## Phase 4 measurements (console; not experiment results)

All in **Microsoft Edge 158** (UA `Edg/158.0.0.0`) on the dev laptop unless noted; small samples, single run, warm Docker.

- **Production image** (`sentinelai:phase4`, `PORT=9000`): page load event 266 ms; batch-of-20 replay steps (D2) 131 / 286 / 241 ms; 3D tab click → canvas 751 ms (lazy chunk 4,105 kB transferred in 152 ms, viewer init 134 ms); inspection-cursor → updated spatial view: first move 1,196 ms (cold: index + detail + spatial), next five 109 / 164 / 32 / 11 / 75 ms (warm target ≤ 200 ms met, n = 5); only `localhost:9000` resources (no tiles, ion or third parties). Main JS 373 kB (117 kB gzip). Idle container memory 41 MiB.
- **Dev server** (unbundled Vite in a container): 3D open ~3.5 s; cursor update ~1.1 s. Not representative of production.
- **WebGL failure** (Edge, `getContext('webgl*')` forced to null): notice shown, 2D schematic shown, 3D tab disabled, no leftover viewer.
- **Playwright** (headless Chromium in the Playwright 1.65.2 image, **not Edge**): full operator flow passed, including 3D canvas rendering in that browser, second-context isolation (foreign mission link → new mission), 390 px with no page-level horizontal overflow, no third-party requests, no failed responses, no console errors. Screenshots: `artifacts/phase4/playwright/`.
- **Groq label check (1 approved billed question, production image with `.env`, D2 full replay):** UI label `AI: Groq`; 2 rounds, 1 tool call; ledger 1,340 + 1,921 = **3,261 input / 142 + 174 = 316 output tokens**, est. $0.0013; server latency 2,271 ms (UI 2,389 ms); pending indicator shown. Same documented failure case as the Phase 3 smoke: correct count and times, cites visit events E0001/E0005, no identity-unverified caveat. Unscored (n = 1). Screenshot `artifacts/phase4/edge-prod-analyst-ai-groq-D2.jpg`.
- **Not verified:** screen-reader pass and full keyboard-only walk-through (human), 1280×720 in Edge (Playwright covered 1440×900 and 390 px), hosted deployment.


## Hosted deployment checks — https://droneai.onrender.com (2026-12-10)

Deployed by the human (Render, Docker, free tier) from `master` `70f88df` (checks ran before the D-027 fixture commit was pushed; it changes only a test value). Checked by Claude with **curl from the dev laptop (India)**, not in Edge: the Edge extension was not connected. Single runs, small samples.

| Check | Result |
|---|---|
| `GET /api/health` | **PASS** — 200, `status ok`, `reasoning_mode llm`, `reasoning_provider groq` |
| Deep link `GET /incidents` | **PASS** — 200 `text/html`, SPA shell |
| Missing static asset / unknown API path | **PASS** — real 404 `application/json`, not SPA HTML |
| Cesium static files (`/cesiumStatic` Assets, Workers, Widgets) | **PASS** — 200 with correct content types |
| `POST /api/v1/missions` with own Origin | **PASS** — 201 |
| Session cookie flags | **PASS** — `HttpOnly; SameSite=lax; Secure; Path=/; Max-Age=7200` (`Secure` proves the app sees `https`, i.e. `FORWARDED_ALLOW_IPS=*` works) |
| `POST …/replay/step` with own Origin | **PASS** — 200, revision 0 → 1 |
| Same request ID repeated | **PASS** — 200, revision stays 1 (idempotent) |
| Stale `expected_revision` | **PASS** — 409 `stale_revision` with current snapshot |
| Foreign Origin | **PASS** — 403 `Origin not allowed` |
| Another session reads the mission | **PASS** — 404 |
| Timings (warm) | health 0.36–0.40 s; replay step 0.36 s; other POSTs 0.39–0.80 s (network round trip included) |
| **Cold-start time** (first request after ≥ 15 min idle) | **UNVERIFIED** — service was already awake (first request 1.16 s) |
| **3D loading or WebGL fallback** in a browser | **UNVERIFIED** — needs Edge |
| **Mode label in the UI** (`AI: Groq`) | **UNVERIFIED** — health reports Groq; the UI label was not observed |

Not distinguishable from outside: whether own-Origin POSTs pass via the same-origin rule (Host passed through unchanged) or via `SENTINEL_ALLOWED_ORIGINS`; either way they work.
