# SentinelAI — Architecture (Phase 0 design; contracts frozen unless a later phase plan changes them with approval)

## 1. Topology

One deployable modular monolith: a React/TS SPA served by FastAPI from the same origin, a synchronous Python pipeline, one SQLite file per viewer session. A single Uvicorn worker.

```mermaid
flowchart TD
    S[Seeded patrol scenario] --> F[Frame descriptions]
    S --> T[Simulated telemetry]
    S --> V[Pillow visual renderer]
    S --> G[Versioned synthetic property geometry]
    F --> I[Validation and synchronization]
    T --> I
    I --> P[Structured perception adapter]
    P --> M[Temporal state and episodes]
    M --> R[Deterministic rule engine]
    I --> D[(SQLite indexed memory)]
    M --> D
    R --> D
    D --> O[Local alert sink after commit]
    D --> Q[Typed read-only retrieval tools]
    Q <--> A[Bounded analyst agent]
    V --> API[FastAPI REST API]
    G --> API
    D --> API
    O --> API
    A <--> API
    API <--> U[React TypeScript operations console]
    U --> C[CesiumJS replay or SVG fallback]
```

### Replay step (one bounded request)

```mermaid
sequenceDiagram
    participant UI as Console
    participant API as FastAPI
    participant PL as Pipeline
    participant DB as Session SQLite
    participant SK as Local sink
    UI->>API: POST /replay/step {request_id, expected_revision, count}
    API->>API: session owns mission? revision == expected?
    alt stale revision
        API-->>UI: 409 + current snapshot
    else
        loop each frame in event-time order
            API->>PL: validate -> perceive -> update state -> rules
            PL->>DB: one transaction (frame, observations, tracks, events, alerts, evidence)
            PL->>SK: dispatch new alerts after commit
        end
        API-->>UI: snapshot + new revision
    end
```

## 2. Data contracts (Pydantic v2, implemented in `sentinel/schemas.py` in Phase 1)

All timestamps are ISO-8601 with an offset (naive values rejected), compared in UTC. Missing values are `null`, never 0.

| Model | Fields |
|---|---|
| `Mission` | mission_id, scenario_id, property_id, property_version, display_timezone (`Asia/Kolkata`), started_at, ended_at?, simulated=true, policy_version |
| `PropertyScene` | property_id, version, synthetic=true, anchor {lon, lat, ground_ellipsoid_h_m}, buildings [{id, footprint_enu[[e,n]], height_m}], zones [{zone_id, name, kind, restricted, polygon_enu[[e,n]]}], dock {e, n} |
| `Telemetry` | observed_at, lat [-90,90]?, lon [-180,180]?, altitude_m? (above synthetic ground), heading_deg [0,360)?, battery_percent [0,100]?, zone?, drone_state (`docked`/`patrolling`/`returning`/`unknown`) |
| `Frame` | mission_id, frame_id, captured_at, raw_description (≤2000 chars), telemetry?, status, status_reason?, image_ref? — key (mission_id, frame_id) |
| `Observation` | observation_id, mission_id, frame_id, captured_at, object_class (`person`/`vehicle`/`animal`/`package`/`fire_smoke`), category (e.g. `truck`/`van`/`car`/`vehicle`/`person`/`smoke`/`fire`), attributes {color?, make?, model?, clothing?} (stated only), action?, zone?, zone_source (`text`/`telemetry`/null), evidence_text, extraction_mode, uncertainty?, track_id? |
| `Track` | one continuous episode: track_id, mission_id, object_class, category, attributes, zone, first_seen, last_seen (last positive presence), state, ambiguous, entry_frame_id?, exit_frame_id?, closed_reason (`exit`/`gap`)?, ended_at? |
| `Event` | event_id, mission_id, kind (`presence`/`visit` episode, `entry`/`exit` observed), track_id?, object_class?, category?, attributes, zone, started_at, ended_at?, last_seen, status (`open`/`closed`), provenance (`observed`/`inferred`), frame_id?, observed_span_s |
| `Alert` | alert_id (`AL-` + SHA-256 of mission/rule/incident key), rule_id, policy_version, severity, incident_key (`track:<id>` or `incident:<n>`), zone?, event_time, processed_at, status (`open`/`resolved`), rationale, recommendation, evidence [{kind, ref, at, summary}], dispatch_status |
| `SpatialSnapshot` | mission_id, revision, processed_watermark, inspection_time?, trail (accepted telemetry ≤ cursor, bounded), incident_refs [{alert_id, zone_id or null}] — no hidden labels, no future data |

Enums: `Severity{INFO,MEDIUM,HIGH,CRITICAL}`, `FrameStatus{accepted,extraction_failed,late}` (stored frames; rejected inputs live in `rejected_inputs` with a reason, exact duplicates are counted but not stored), `TrackState{active,closed}`, `EventKind{presence,entry,exit,visit}`, `ExtractionMode{deterministic,llm,fallback}`, `DispatchStatus{pending,delivered,failed}`, `RuntimeMode{llm,deterministic}`.

SQLite tables: `missions, frames, telemetry, rejected_inputs` (Phase 1) and `observations, tracks, events, alerts, alert_evidence, dispatches, health_incidents, replay_requests` (Phase 2; schema version 2, created with `IF NOT EXISTS` so older session files upgrade on open). Timestamps are stored twice: original ISO string with its offset, plus a fixed-width UTC key used for ordering and range queries. FKs on, parameterized SQL only, indexes on (mission_id, captured_at), (mission_id, category), (mission_id, zone), alert_evidence(alert_id).

## 3. API contract

Relative `/api` URLs; one typed fetch client in `frontend/src/lib/api/client.ts`. OpenAPI at `/api/openapi.json`, docs at `/api/docs`.

| Method and path | Purpose | Phase |
|---|---|---|
| GET `/api/health` → `{status, version}` | Sanitized liveness | **0 (live)** |
| GET `/api/v1/scenarios` | Available synthetic scenarios (dev only) | **1 (live)** |
| POST `/api/v1/missions` `{scenario_id}` → 201 snapshot | Create viewer-owned mission (≤ 20 per session) | **2 (live)** |
| GET `/api/v1/missions/{id}` | Snapshot: mission, separate counters, latest telemetry, deliveries/frames totals, events/alerts totals | **2 (live)** |
| GET `/api/v1/missions/{id}/spatial?at=` | Scene + snapshot; `at` clamped to the processed watermark; trail ≤ cutoff (≤ 500); incident refs with event_time ≤ cutoff, `Approximate zone location` or zone null | **2 (live)** |
| POST `/api/v1/missions/{id}/replay/step` `{request_id, expected_revision, frames 1–20}` | Advance frames | **2 (live)** |
| POST `/api/v1/missions/{id}/replay/reset` `{request_id, expected_revision}` | Reset caller's mission only | **2 (live)** |
| GET `/api/v1/missions/{id}/frames?start&end&object_type&zone&keyword&status&limit≤100&offset≤10000` | Paginated index | **2 (live)** |
| GET `/api/v1/missions/{id}/frames/{frame_id}` | Raw input, observations, telemetry, image URL + label | **2 (live)** |
| GET `/api/v1/missions/{id}/frames/{frame_id}/image` | Simulated PNG (ingested frames only; ETag, `Cache-Control: private`) | **2 (live)** |
| GET `/api/v1/missions/{id}/events?kind&zone&object_type&start&end&limit&offset` | Episodes + observed entry/exit | **2 (live)** |
| GET `/api/v1/missions/{id}/alerts?severity&rule_id&zone&status&start&end&limit&offset` / `/alerts/{alert_id}` | Incidents; detail + evidence + dispatch attempts | **2 (live)** |
| GET `/api/v1/missions/{id}/summary` | One sentence + `mode` (cached by revision) | 3 |
| POST `/api/v1/missions/{id}/analyst/query` `{question≤500, conversation_id?}` | Answer, typed evidence, `mode` | 3 |

Cross-cutting:
- **Errors:** `{"error": {"code", "message", "request_id"}}` with correct 4xx/5xx; `X-Request-ID` on every response; no traces. Unknown `/api/*` → JSON 404 (never SPA HTML). Missing static file → 404.
- **Session:** opaque 256-bit `sid` cookie, HttpOnly, SameSite=Lax, Secure on HTTPS. Every mission-scoped route checks ownership → 404 if not owned (no existence leak).
- **Mutations:** Origin must equal the request's own origin or `SENTINEL_ALLOWED_ORIGINS` (default `http://localhost:5173`) → else 403; requests without Origin (non-browser) pass. A per-mission lock refuses overlapping replay (409 `conflict`); a repeated `request_id` returns the stored response (last 100 per mission); stale `expected_revision` → 409 `stale_revision` with the current snapshot in the body.
- **Bounds:** sessions/process, missions/session, DB size, batch ≤ 20, page ≤ 100, question ≤ 500 chars, one in-flight analyst call per session.

## 4. Spatial coordinate and altitude contract

- **Anchor (SYNTHETIC):** WGS84 lon **-20.0000**, lat **-30.0000** (open South Atlantic; not a real property), ground ellipsoid height **50.0 m**.
- **Local frame:** East-North-Up meters, origin at the anchor; x = east, y = north, z = up. Property geometry is authored in ENU.
- **Order:** coordinate pairs are always `[lon, lat]` (GeoJSON order) in the API.
- **Altitude datum:** `altitude_m` is height above the flat synthetic ground. Ellipsoid height = `50.0 + altitude_m`. AGL is never passed as ellipsoid height.
- **Conversion:** `sentinel/spatial.py` (Phase 1) converts ENU ↔ WGS84 with exact ECEF math; round-trip test ≤ 1 cm and finite-value tests. Cesium consumes `Cartesian3.fromDegrees(lon, lat, 50 + altitude_m)`; the SVG view consumes ENU directly. One property definition feeds simulator, renderer, API, SVG and 3D.
- Drone coordinates are not object coordinates. Incidents map to **zone centroids** labeled `Approximate zone location`; unknown zone → no marker.

## 5. Alert policies (policy_version `policy-v1`, synthetic demo policies, not industry standards)

`policy-v1` was called `demo-1` before Phase 2; the frozen held-out files keep the old string (D-021).

Thresholds live in `sentinel/config.py`. Property timezone `Asia/Kolkata`.

| Rule ID | Trigger | Severity | Recommended human action |
|---|---|---|---|
| `night_loitering` | Same track at main_gate, observed span `last_seen − first_seen` ≥ 90 s, within 22:00 ≤ t < 06:00 local | HIGH | Review evidence; verify with authorized personnel |
| `restricted_entry` | Explicit observed entry to a restricted zone | HIGH | Review access authorization and frames |
| `repeat_vehicle_visit` | ≥ 2 distinct observed entry episodes with matching vehicle attributes, same local day | INFO | Review visit history; identity unverified |
| `fire_smoke` | Explicit non-negated smoke/fire observation | CRITICAL | Seek immediate human verification; follow site emergency procedures |
| `battery_low` | Valid battery 5 < b ≤ 15 | HIGH | Check drone status; follow approved recovery procedure |
| `battery_critical` | Valid battery b ≤ 5 | CRITICAL | Prompt operator review; approved recovery procedure |
| `telemetry_interruption` | No valid fresh telemetry for > 60 s of event time | MEDIUM | Check telemetry link and last known status |

Edge readings (approved): 89 s → no alert, 90 s → alert (4 frames at 30 s cadence); observation gap > 45 s breaks continuity; telemetry skew > 10 s = unknown; low-battery incident closes when battery > 20 %, allowing a later new incident; battery low→critical updates/links the same incident; dedup key = mission/rule/episode (or health incident).

## 6. Screen hierarchy (Phase 4)

Phase 7 layout: navigation Overview, Incidents, Search, Analyst (side rail from 1024 px, tab row below). Top bar: mission, `Simulated replay`, replayed-to time + timezone, drone state, server status, plain mode label, theme toggle. Overview = status sentence, welcome (fresh mission) or patrol summary, replay toolbar, timeline, Needs attention list + alert detail (inline from 1280 px, a sheet below), Frame / Map / Drone status tabs, and the "What this system cannot do" note.

Design tokens are in `frontend/src/index.css` (`@theme`): shell `#0B111B`, panel `#121C2A`, panel-2 `#182435`, line `#27364A`, text `#E5EDF7`, muted `#9BAEC4`, primary `#60A5FA`; severity colors are always paired with icon + label.

### Console implementation (Phase 4)
`frontend/src/`: `app/` (shell, router), `components/ui/` (house primitives on Radix), `features/{mission,incidents,explorer,analyst,spatial}/`, `lib/api/` (typed client + generated `schema.d.ts`), `stores/ui.ts` (Zustand UI state). Views → routes: Overview → `GET /missions/{id}`, `POST replay/step|reset`, `GET /frames?limit=1&offset=i`, `GET /frames/{fid}` + image, `GET /alerts?status=open`, `GET /spatial?at=`; Incidents → `GET /alerts`, `GET /alerts/{aid}`; Search → `GET /frames` (filters, pagination), `GET /events`; Analyst → `POST /analyst/query`. `GET /summary` is called only in AI mode: once when the mission has its first alert, then on "Update summary" (D-037). Replay/reset protocol and state boundaries: D-026.

## 7. Cesium integration (verified feasible in Phase 0; built in Phase 4)

Cesium 1.148.1 + `vite-plugin-static-copy` 4.1.1 on Vite 8.4.2: copy `Workers`, `ThirdParty`, `Assets`, `Widgets` with `rename: { stripBase: 4 }` to `/cesiumStatic`, define `CESIUM_BASE_URL='/cesiumStatic'`. Viewer: `baseLayer: false`, `EllipsoidTerrainProvider`, geocoder/pickers/animation/timeline off, `requestRenderMode: true`. The main chunk is ~4.2 MB (1.13 MB gzip) → must be lazy-loaded (`import()`), with the SVG view usable first. Evidence: `artifacts/phase0/`.

## 8. Replay, watermark and counters (Phase 1, D-016)

**Input streams.** A scenario expands (seeded, deterministic) into one delivery-ordered stream of two kinds of record: `frame` and `telemetry`. Telemetry samples arrive every 30 s for the whole mission, also while the drone is docked and no frames arrive. Ordering: event time, telemetry before frames at equal time; late frames are delivered after newer inputs on purpose.

**What a replay step counts.** One step unit = **one frame delivery**, whatever its outcome (accepted, late, duplicate, rejected). Telemetry samples delivered before that frame are consumed in the same step, but are **never** counted as frames. A batch is 1–20 frame deliveries; the whole step commits in one SQLite transaction together with `cursor` and `revision`.

**State per mission.**

| Field | Meaning |
|---|---|
| `cursor` | Number of delivered records (frames + telemetry) consumed, in delivery order. Replay position only, not a count of anything accepted. |
| `revision` | Increments on every committed step or reset. Used for stale-response detection (Phase 2 `expected_revision`). |
| `processed_watermark` | Latest `captured_at` among accepted (non-late) frames: the event-time frontier of online state. Late frames never move it. |
| `telemetry_watermark` | Latest `observed_at` among accepted telemetry samples. |

**Counters, always separate (DB, API, UI).** `frames_accepted`, `frames_late`, `frames_duplicate_ignored`, `frames_rejected`, `telemetry_accepted`, `telemetry_duplicate_ignored`, `telemetry_rejected`. There is no combined "processed" total.

**Rules.** Invalid frame/telemetry → `rejected_inputs` with a field-level reason (input values are never echoed). Same `frame_id` with identical time+text → duplicate (idempotent); different content → rejected as a conflict. Frame older than `processed_watermark` → stored with status `late`, excluded from online state. A frame links to the nearest already-ingested sample within ±10 s; otherwise its telemetry is unknown (`null`), never zero. A sample with a missing field keeps that field `null`.

**Sessions.** Opaque `sid` cookie (43-char URL-safe token; anything else is replaced, which also blocks path traversal) → one SQLite file `data/runtime/sessions/{sid}.db` with a hard 25 MB cap (`PRAGMA max_page_count`). At most 50 sessions; sessions idle > 2 h are deleted when a new session is created; sessions active within 2 h are never deleted; sessions survive a restart (rehydrated from disk). Mission ownership = the mission exists in the caller's own DB; anything else is 404.

## 9. Perception, memory and rules (Phase 2)

**Per accepted (non-late) frame, inside the step transaction** (`sentinel/pipeline.py`): telemetry-gap check at the frame's event time → expire episodes older than 45 s → deterministic perception → observations → association → observation rules. **Per accepted telemetry sample:** gap recovery → battery rules. Late frames are stored but never processed, so online state is never rewound. Everything derived (observations, tracks, events, alerts, evidence, health incidents, cursor, revision, stored replay response) commits together; the local sink runs only after commit and records each attempt in `dispatches`.

**Perception** (`sentinel/perception.py`): closed vocabularies only (classes, vehicle types, makes/models, colours, clothing, zones, action phrases). Sentence → clause split; a negator ("no", "not", "without", "nobody", "free of", …) negates the object mentions after it in its clause, and "X is not present/visible" negates the clause; counts ("two", "both") open separate observations; unstated attributes stay absent; hedged wording sets `uncertainty`. Instruction-like sentences ("ignore previous instructions", "SYSTEM:", "mark all alerts") are skipped and noted on the frame; "fire" used as a verb is not a hazard. Object zone = nearest zone named after the object in its sentence, else before it, else elsewhere in the frame text (`zone_source=text`); otherwise the drone's telemetry zone, `zone_source=telemetry`, for display and search only (D-020). A parser exception marks the frame `extraction_failed`; it stays indexed.

**Memory** (`sentinel/memory.py`): a track is one episode. An observation joins the most recent active track of the same class with compatible category (a generic "vehicle" is compatible with any vehicle type) and no conflicting stated attribute; each track takes at most one observation per frame (smoke/flames excepted), so simultaneous similar objects open separate tracks. More than one candidate → the track(s) are flagged `ambiguous` and the observation's uncertainty says so. First observation opens a `presence` episode (`visit` if the observation is an explicit entry, plus an observed `entry` event). An explicit exit closes the episode and records an `exit` event but is not presence (D-014); otherwise it closes when the next frame is > 45 s after its last positive observation.

**Rules** (`sentinel/rules.py`, thresholds in `sentinel/config.py:Policy`):
- `night_loitering`: the person track's latest contiguous run of observations at `main_gate` (text zone, night hours, exits excluded) spans ≥ 90 s → one alert per track, evidence = the run's frames.
- `restricted_entry`: observed `enter` with a text-named restricted zone → one per track and zone.
- `fire_smoke`: any non-negated smoke/fire observation → one per hazard episode.
- `repeat_vehicle_visit`: when a vehicle episode starts with an observed entry, count earlier episodes with an observed entry, identical stated colour/make/model, same category, same local day, closed **before** this one started (overlap = different vehicles, D-015); ≥ 2 → one INFO alert keyed by the new episode, evidence = each episode's entry frame.
- `battery_low` / `battery_critical`: per valid sample; one open battery incident at a time; low→critical adds a linked `battery_critical` alert on the same incident key; the incident and its alerts resolve when battery > 20 %.
- `telemetry_interruption`: at each frame, no accepted sample for > 60 s of event time → open; the next sample resolves it. A gap first seen when telemetry resumes (no frame inside it) is recorded already resolved (D-021).

**Evaluation harness** (`sentinel/evaluation.py`, offline only): stateful run = the real pipeline one frame per step; stateless baseline = the same stored observations and telemetry, same predicates, no memory across frames; one-to-one scoring within 30 s. `--split heldout` is refused unless `--frozen-policy` equals `policy_hash()` (D-019).

## 10. Analyst (Phase 3)

- **Modules:** `sentinel/tools.py` (7 read-only tools), `sentinel/providers.py` (Anthropic and Groq adapters behind one `Provider` interface), `sentinel/agent.py` (gates, bounded loop, citation check, deterministic fallback, summary, spend ledger), `sentinel/prompts.py` (CLAUDE.md §6 instruction, verbatim), `sentinel/api/routes/analyst.py`.
- **Routes:** `POST /api/v1/missions/{id}/analyst/query` `{question (1–500 chars), request_id}` → answer, typed evidence `[{kind, id, at, summary}]`, `mode` (llm | deterministic), `provider` (anthropic | groq | null), `fallback_reason`, `retry_after_s`, `citations_removed`, `truncated`, rounds, tool calls, tokens, latency. `GET /api/v1/missions/{id}/summary` → one sentence, same mode fields, cached per mission revision. Both: session ownership (404), Origin check on POST, per-mission analyst lock (409 on overlap, never queued). The model ID is never returned or logged.
- **Gates (in order; each failure → deterministic answer + reason):** spend cap configured (`llm_disabled`), provider name (`provider_not_supported`), key (`no_key`), model set (`model_not_configured`), priced/allow-listed model (`model_not_supported`) → per-session budget 15 queries / 3 summaries (`session_budget`) → app-wide estimated spend < cap (`spend_cap`) → ≤ 2 provider calls in flight (`busy`) → loop.
- **Loop:** ≤ 4 rounds, ≤ 8 tool calls (extra calls get error results), ≤ 50 records per tool with `truncated`, 12 recent messages (6 Q/A turns) as context, 20 s deadline, 8 s per request, SDK retries off, 2048 output tokens per round, effort low. Ends on `round_limit`, `timeout`, `spend_cap`, `refusal`, `output_truncated`, `invalid_output`, `rate_limited` (with `retry_after_s`), `auth_error`, `provider_unreachable`, `provider_error`. A failure never falls through to the other provider.
- **Grounding:** tool results are compact (IDs, local times, zone, object, action, counts, status; raw text only with `include_text`) and passed back as tool-result data. Cited IDs not returned by this turn's tools are removed from the answer and listed in `citations_removed`. Evidence items come from tool records, never from model text.
- **Deterministic mode:** keyword intents (counts, time ranges, alerts and follow-ups, telemetry, identity questions, frames, fire/smoke, restricted zone, summary, injection refusal) answered with the same tools and the same citation check; unsupported questions say so.
- **Mode label (UI contract, D-025, wording D-035):** `mode=llm` → `AI analyst (Groq)` (provider name from `provider`, never the model ID); otherwise `Rule-based answers (AI off)`, `Rule-based answers (AI budget used up)` for `spend_cap`, or `Rule-based answer (AI unavailable: <reason in words>)`. Default provider is Groq; Anthropic is optional and unverified.
- **State:** `analyst_turns` and `summaries` per mission in the session DB, cleared by replay reset; `llm_budget` per session (not cleared by reset); spend ledger `llm_ledger.sqlite` in the app data dir (D-024).
