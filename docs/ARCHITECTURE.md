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
| `Observation` | observation_id, mission_id, frame_id, category (`person`/`vehicle`/`animal`/`smoke`/`fire`/`other`), attributes {color?, make?, model?}, action?, zone?, evidence_text, extraction_mode, uncertainty?, track_hint? |
| `Track` | track_id, mission_id, category, attributes, zone, first_seen, last_seen, state, ambiguous, observation_ids |
| `Event` | event_id, mission_id, kind, track_id?, zone, started_at, ended_at?, last_seen, status (`open`/`closed`), provenance (`observed`/`inferred`) |
| `Alert` | alert_id (stable hash of mission/rule/episode key), rule_id, policy_version, severity, incident_key, event_time, processed_at, rationale, recommendation, evidence_ids, dispatch_status |
| `SpatialSnapshot` | mission_id, revision, processed_watermark, inspection_time?, trail (accepted telemetry ≤ cursor, bounded), incident_refs [{alert_id, zone_id or null}] — no hidden labels, no future data |

Enums: `Severity{INFO,MEDIUM,HIGH,CRITICAL}`, `FrameStatus{accepted,extraction_failed,late}` (stored frames; rejected inputs live in `rejected_inputs` with a reason, exact duplicates are counted but not stored), `TrackState{active,closed}`, `EventKind{presence,entry,exit,visit}`, `ExtractionMode{deterministic,llm,fallback}`, `DispatchStatus{pending,delivered,failed}`, `RuntimeMode{llm,deterministic}`.

SQLite tables: `missions, frames, telemetry, rejected_inputs` (Phase 1) and `observations, tracks, events, alerts, alert_evidence` (Phase 2). Timestamps are stored twice: original ISO string with its offset, plus a fixed-width UTC key used for ordering and range queries. FKs on, parameterized SQL only, indexes on (mission_id, captured_at), (mission_id, category), (mission_id, zone), alert_evidence(alert_id).

## 3. API contract

Relative `/api` URLs; one typed fetch client in `frontend/src/lib/api/client.ts`. OpenAPI at `/api/openapi.json`, docs at `/api/docs`.

| Method and path | Purpose | Phase |
|---|---|---|
| GET `/api/health` → `{status, version}` | Sanitized liveness | **0 (live)** |
| GET `/api/v1/scenarios` | Available synthetic scenarios | 1 |
| POST `/api/v1/missions` `{scenario_id}` | Create viewer-owned mission | 2 |
| GET `/api/v1/missions/{id}` | Snapshot, counters, latest telemetry, revision | 2 |
| GET `/api/v1/missions/{id}/spatial?at=` | Geometry, bounded trail ≤ cursor, zone incident refs | 2 |
| POST `/api/v1/missions/{id}/replay/step` `{request_id, expected_revision, count≤20}` | Advance frames | 2 |
| POST `/api/v1/missions/{id}/replay/reset` `{request_id}` | Reset caller's mission only | 2 |
| GET `/api/v1/missions/{id}/frames?from&to&object&zone&q&cursor&limit≤100` | Paginated index | 1–2 |
| GET `/api/v1/missions/{id}/frames/{frame_id}` | Raw input, observations, telemetry, image ref | 1–2 |
| GET `/api/v1/missions/{id}/events` | Episodes | 2 |
| GET `/api/v1/missions/{id}/alerts` / `/alerts/{alert_id}` | Incidents, detail + evidence | 2 |
| GET `/api/v1/missions/{id}/summary` | One sentence + `mode` (cached by revision) | 3 |
| POST `/api/v1/missions/{id}/analyst/query` `{question≤500, conversation_id?}` | Answer, typed evidence, `mode` | 3 |

Cross-cutting:
- **Errors:** `{"error": {"code", "message", "request_id"}}` with correct 4xx/5xx; `X-Request-ID` on every response; no traces. Unknown `/api/*` → JSON 404 (never SPA HTML). Missing static file → 404.
- **Session:** opaque 256-bit `sid` cookie, HttpOnly, SameSite=Lax, Secure on HTTPS. Every mission-scoped route checks ownership → 404 if not owned (no existence leak).
- **Mutations:** Origin allowlist check; serialized per mission; idempotent by request_id; stale `expected_revision` → 409 + current state.
- **Bounds:** sessions/process, missions/session, DB size, batch ≤ 20, page ≤ 100, question ≤ 500 chars, one in-flight analyst call per session.

## 4. Spatial coordinate and altitude contract

- **Anchor (SYNTHETIC):** WGS84 lon **-20.0000**, lat **-30.0000** (open South Atlantic; not a real property), ground ellipsoid height **50.0 m**.
- **Local frame:** East-North-Up meters, origin at the anchor; x = east, y = north, z = up. Property geometry is authored in ENU.
- **Order:** coordinate pairs are always `[lon, lat]` (GeoJSON order) in the API.
- **Altitude datum:** `altitude_m` is height above the flat synthetic ground. Ellipsoid height = `50.0 + altitude_m`. AGL is never passed as ellipsoid height.
- **Conversion:** `sentinel/spatial.py` (Phase 1) converts ENU ↔ WGS84 with exact ECEF math; round-trip test ≤ 1 cm and finite-value tests. Cesium consumes `Cartesian3.fromDegrees(lon, lat, 50 + altitude_m)`; the SVG view consumes ENU directly. One property definition feeds simulator, renderer, API, SVG and 3D.
- Drone coordinates are not object coordinates. Incidents map to **zone centroids** labeled `Approximate zone location`; unknown zone → no marker.

## 5. Alert policies (policy_version `demo-1`, synthetic demo policies, not industry standards)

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

Left rail: SentinelAI · Overview · Incidents · Frame Explorer · AI Analyst. Top strip: mission, `SIMULATION / REPLAY`, mission clock + timezone, drone/dock state, API status, reasoning mode. Overview = counters + 16:9 frame viewport + replay toolbar + right incident panel + `3D property` / `Simulated frame` tabs.

Design tokens are in `frontend/src/index.css` (`@theme`): shell `#0B111B`, panel `#121C2A`, panel-2 `#182435`, line `#27364A`, text `#E5EDF7`, muted `#9BAEC4`, primary `#60A5FA`; severity colors are always paired with icon + label.

## 7. Cesium integration (verified feasible in Phase 0)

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
