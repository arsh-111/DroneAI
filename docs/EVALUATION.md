# SentinelAI — Evaluation Protocol (designed Phase 0; no results yet)

Synthetic metrics only. They are not real-world CV, tracking or safety validation. Every number reported later must come from a recorded run in `artifacts/evaluation/` with its command, config, seed, environment and raw output.

## Fixture split (frozen before rule tuning)

Runtime inputs and labels are kept apart; runtime code never reads `data/evaluation/`.

```text
data/scenarios/dev/*.jsonl        runtime frames + telemetry, used for development
data/scenarios/heldout/*.jsonl    runtime frames + telemetry, never used for tuning
data/evaluation/heldout_labels.json   expected incidents / episodes / visit counts
```

**Dev (8; D1–D4 in Phase 1, D5–D8 in Phase 2):** normal day patrol; blue Ford F150 at garage ~12:00 + separate later visit; nighttime person at main gate ~00:01 for 100 s; short benign presence 60 s; smoke; battery 16 → 4 → 22; telemetry gap; duplicate/conflicting/out-of-order frames.

**Held-out (8, frozen v1):** H1 matching truck visits, H2 89 vs 90 s, H3 gap split, H4 simultaneous similar vans, H5 negation + restricted entry + smoke, H6 midnight + prompt injection, H7 battery recovery/relapse + telemetry gap, H8 daytime gate presence + local-day boundary. 311 frames, 8 expected alerts.

**Freeze process:** Claude drafts held-out scenarios + labels in Phase 1 → the human reviews and signs off → committed with a SHA-256 manifest → only then are rules written/tuned (Phase 2). Any later label change is disclosed and the affected run is labeled exploratory.

## Policy interpretations used by the labels (accepted 2026-12-09)

- **Exit reports are not presence** (D-014): an explicit exit closes an episode but does not count toward dwell; an observed entry counts as the first presence frame.
- **Simultaneous similar vehicles are not a repeat visit** (D-015): only sequential, non-overlapping entry episodes count.
- **Health inputs come from the telemetry stream** (D-016), including while docked.

Frozen held-out set: v1, see `docs/HELDOUT_REVIEW.md` and `data/evaluation/MANIFEST.sha256` (D-013).

## Experiment A (required) — stateless vs stateful

- Same held-out scenarios and identical perception outputs for both systems.
- **Stateless baseline:** flags each nighttime gate-presence frame (no duration state); counts each entry observation as a visit (no episode consolidation). Same rule set otherwise; not deliberately crippled.
- **Matching:** one-to-one by mission, rule, zone/episode, with event-time tolerance of one frame interval (30 s). Unmatched predictions (incl. duplicates) = FP; unmatched truths = FN.
- **Metrics:** precision, recall, F1, duplicate alerts, absolute distinct-visit count error, time-to-alert split into event-time threshold delay and processing delay. Undefined metrics (0/0) are reported as `n/a` with raw counts. Small-sample caveat stated.

## Experiment B (required) — indexing and scaling

100 / 1,000 / 10,000 generated text frames (no rendering), separate from demo sessions. Indexed vs unindexed equivalent queries, result sets checked identical. Report ingestion throughput, DB size, time and object query p50/p95 over repeated runs (warm and cold), `EXPLAIN QUERY PLAN`, hardware and versions.

## Experiment C (optional) — deterministic vs LLM perception

Attempted only after core gates pass and after the Phase 3 call budget is approved. Same held-out descriptions with annotated objects/attributes/actions; precision/recall or exact match, attribute correctness, invalid-output rate, latency, observed tokens/cost, model/config. If skipped, the reason is written here.

## Experiment D (required) — analyst grounding

Fixed question set: object counts, time ranges, alert rationale, follow-up reference, absent evidence, ambiguous identity, prompt injection. Independent expected answers written first; measure correctness (manual), unsupported claims, citation validity, latency. LLM mode and deterministic fallback are evaluated and reported separately; no model accuracy is reported for runs where no model call happened.

## Supplementary — spatial replay verification

Fixed mission: sampled positions, altitude conversion, trail cutoff, zone associations vs stored data; pass/fail counts; Microsoft Edge version, cold load, warm cursor latency, fallback behavior.

## Test browser

Microsoft Edge 158.0.4370.61 (Chromium 158.0.8127.108), Windows 11, driven via the Claude-in-Chrome extension; Playwright later uses the `msedge` channel.
