# SentinelAI — Feature Specification (approved Phase 0, 2026-12-09)

SentinelAI is a stateful, evidence-grounded drone security analyst over **simulated** text frame descriptions and synchronized telemetry. It is a demonstration, not certified surveillance or a flight controller.

## R1 — Ingest, index and search every accepted frame
Ingest synchronized mission observations (frame text + telemetry), index every accepted frame, and preserve searchable object/activity context.

Acceptance:
- Every valid frame is stored and indexed, including frames with no detections or missing telemetry.
- Invalid frames are recorded separately with a reason; late/out-of-order frames are kept with `late` status and excluded from online state; exact duplicates are idempotent, conflicting duplicates rejected.
- Frames are searchable by time range, object category, zone and keyword, paginated; structured queries do not depend on FTS.
- Example log line: `Blue Ford F150 observed at garage, 12:00`.

## R2 — Stateful, deduplicated, evidence-backed alerts
Maintain cross-frame state (tracks, episodes) and generate timely, deduplicated, evidence-backed security and drone-health alerts with human-review recommendations.

Acceptance:
- Rules in `docs/ARCHITECTURE.md` §Alert policies; one alert per rule per episode/health incident.
- Every alert links to the frames/events that support it, its rule ID and policy version.
- Health rules run independently of object extraction. No LLM can approve, suppress or dispatch an alert.
- Works fully without any API key.

## R3 — Operations console with replay, investigation and grounded Q&A
A responsive console with synchronized spatial replay (CesiumJS 3D or SVG fallback), incident/evidence investigation, frame history search, a one-sentence patrol summary, and grounded conversational Q&A.

Acceptance:
- Primary flow: observe mission → detect incident → inspect evidence → search history → ask the analyst.
- Every answer and summary is labeled with the mode that produced it (`LLM` or `Deterministic fallback`); the fallback is a first-class mode that works when the key is missing, invalid, rate-limited or times out.
- All data is labeled `Simulated replay` (top bar, every view); images are labeled `SIMULATED — NOT CAMERA FOOTAGE`.
