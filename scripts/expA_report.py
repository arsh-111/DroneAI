"""Experiment A analysis of the committed held-out raw output (Phase 5). Analysis only: no rule,
scorer or loader code here, and the raw file is never modified.

Reads the raw output and (after the single run, now permitted) the held-out labels. For evidence
overlap it replays the stateful pipeline at the frozen tree and first checks that the replayed
predictions are identical to the raw output; if not, it refuses.

Usage: python scripts/expA_report.py  -> artifacts/evaluation/expA_heldout_report.{json,md}
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel.evaluation import (  # noqa: E402
    HEALTH_RULES,
    HELDOUT_LABELS,
    ROOT,
    load_heldout_truths,
    run_stateful,
    stateless_predictions,
)

OUT = ROOT / "artifacts" / "evaluation"
RAW = json.loads((OUT / "expA_heldout_raw.json").read_text("utf-8"))
LABELS = json.loads(HELDOUT_LABELS.read_text("utf-8"))


def ratio(a: int, b: int) -> str:
    return f"{a / b:.4f}" if b else f"n/a ({a}/{b})"


def f1(p: str, r: str) -> str:
    if p.startswith("n/a") or r.startswith("n/a"):
        return "n/a"
    p_, r_ = float(p), float(r)
    return f"{2 * p_ * r_ / (p_ + r_):.4f}" if p_ + r_ else "n/a (0/0)"


truths, _ = load_heldout_truths()
by_key = defaultdict(list)
for t in truths:
    by_key[(t.scenario_id, t.rule_id, t.zone)].append(t)

# ---- replay (evidence + identity check) ---------------------------------------------------------
replayed: dict[str, list] = {"stateful": [], "stateless": []}
evidence: dict[tuple, list[str]] = {}
for sid in LABELS["scenarios"]:
    preds, repo, mid, _ = run_stateful(sid, "heldout")
    replayed["stateful"] += preds
    replayed["stateless"] += stateless_predictions(repo, mid, sid)
    for a in repo.query_alerts(mid, limit=100)[0]:
        evidence[(sid, a.rule_id, a.zone, a.event_time)] = [
            e.ref for e in a.evidence if e.kind == "frame"
        ]
    repo.conn.close()


def sig(p) -> str:
    return f"{p.scenario_id} {p.rule_id} {p.zone or '-'} {p.at.isoformat()} {p.ref or ''}".strip()


for system in ("stateful", "stateless"):
    n_raw = RAW[system]["tp"] + RAW[system]["fp"]
    raw_fp = sorted(RAW[system]["false_positives"])
    rep = replayed[system]
    rep_fp = sorted(
        sig(p)
        for p in rep
        if not any(
            t.window[0] <= p.at <= t.window[1] for t in by_key[(p.scenario_id, p.rule_id, p.zone)]
        )
    )
    if len(rep) != n_raw or not set(rep_fp) <= set(raw_fp):
        sys.exit(f"refused: replayed {system} predictions differ from the raw output")

# ---- failure classification ---------------------------------------------------------------------
truth_sr = {(t.scenario_id, t.rule_id) for t in truths}
truth_srz = {(t.scenario_id, t.rule_id, t.zone) for t in truths}
mna = defaultdict(set)  # (scenario, rule) -> frames that must not alert
for sid, sc in LABELS["scenarios"].items():
    for m in sc.get("must_not_alert", []):
        mna[(sid, m["rule_id"])] |= set(m["frames"])


def classify(line: str) -> str:
    sid, rule, zone, *_ = line.split()
    zone = None if zone == "-" else zone
    if (sid, rule, zone) in truth_srz:
        return "duplicate (same scenario/rule/zone as an expected alert; outside its window or already matched)"
    if (sid, rule) in truth_sr:
        return "wrong zone (scenario/rule expected, different zone)"
    return "no expected alert of this rule in this scenario"


report: dict = {
    "source": "artifacts/evaluation/expA_heldout_raw.json (commit 9909ad4, unedited)",
    "freeze_commit": "02591c1",
    "truth_count": RAW["truth_count"],
    "systems": {},
}
md = [
    "| System | Rule | TP | FP | FN | Precision | Recall | F1 |",
    "|---|---|---:|---:|---:|---|---|---|",
]
for system in ("stateful", "stateless"):
    r = RAW[system]
    for rule, m in sorted(r["per_rule"].items()):
        p, rc = ratio(m["tp"], m["tp"] + m["fp"]), ratio(m["tp"], m["tp"] + m["fn"])
        md.append(
            f"| {system} | {rule} | {m['tp']} | {m['fp']} | {m['fn']} | {p} | {rc} | {f1(p, rc)} |"
        )
    p, rc = ratio(r["tp"], r["tp"] + r["fp"]), ratio(r["tp"], r["tp"] + r["fn"])
    md.append(
        f"| **{system}** | **all** | **{r['tp']}** | **{r['fp']}** | **{r['fn']}** | **{p}** | **{rc}** | **{f1(p, rc)}** |"
    )
    fps = r["false_positives"]
    mna_hits = sorted(
        x for x in fps if len(x.split()) == 5 and x.split()[4] in mna[(x.split()[0], x.split()[1])]
    )
    report["systems"][system] = {
        "tp": r["tp"],
        "fp": r["fp"],
        "fn": r["fn"],
        "duplicates": r["duplicates"],
        "event_time_delay_s": r["event_time_delay_s"],
        "processing_ms": r["processing_ms"] or "n/a (offline batch, not measured per prediction)",
        "fp_by_class": dict(Counter(classify(x) for x in fps)),
        "fp_by_scenario_rule": dict(Counter(" ".join(x.split()[:2]) for x in fps)),
        "must_not_alert_frames_hit": mna_hits,
        "false_positives": fps,
        "missed": r["missed"],
    }

# ---- evidence overlap (object alerts only) ------------------------------------------------------
overlap = []
for sid, sc in LABELS["scenarios"].items():
    for a in sc["expected_alerts"]:
        row = {
            "scenario": sid,
            "rule_id": a["rule_id"],
            "zone": a["zone"],
            "fire_frame": a["fire_frame"],
        }
        if a["rule_id"] in HEALTH_RULES:
            row["evidence"] = (
                "evidence type differs (alerts cite telemetry samples; labels list frames); not scored"
            )
        else:
            t = next(
                t
                for t in truths
                if t.scenario_id == sid and t.ref == a["fire_frame"] and t.rule_id == a["rule_id"]
            )
            got = next(
                (
                    v
                    for (s, r, z, at), v in evidence.items()
                    if (s, r, z) == (sid, a["rule_id"], a["zone"])
                    and t.window[0] <= at <= t.window[1]
                ),
                [],
            )
            want, inter = set(a["evidence_frames"]), set(a["evidence_frames"]) & set(got)
            row.update(
                label_frames=len(want),
                alert_frames=len(got),
                shared=len(inter),
                label_coverage=ratio(len(inter), len(want)),
                fire_frame_cited=a["fire_frame"] in got,
            )
        overlap.append(row)
report["stateful_evidence_overlap"] = overlap
report["distinct_vehicle_visit_abs_error"] = RAW["distinct_vehicle_visit_abs_error"]
report["per_frame_step_ms"] = RAW["per_frame_step_ms"]

(OUT / "expA_heldout_report.json").write_text(
    json.dumps(report, indent=2, default=str) + "\n", "utf-8"
)
(OUT / "expA_heldout_report.md").write_text("\n".join(md) + "\n", "utf-8")
print("\n".join(md))
print(json.dumps({k: v for k, v in report.items() if k != "systems"}, indent=1, default=str))
for s, v in report["systems"].items():
    print(
        s,
        {
            k: v[k]
            for k in (
                "duplicates",
                "event_time_delay_s",
                "processing_ms",
                "fp_by_class",
                "fp_by_scenario_rule",
                "must_not_alert_frames_hit",
                "missed",
            )
        },
    )
