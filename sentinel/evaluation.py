"""Offline evaluation harness (not imported by runtime code; tests enforce this).

Stateful = the real pipeline. Stateless baseline = the same perception output and the same rule
predicates, evaluated one frame / one sample at a time with no memory across frames (no tracks,
episodes, dwell, dedup or incident state). That isolates the variable Experiment A tests.

Held-out runs are gated: `--split heldout` is refused unless `--frozen-policy` equals the current
policy hash (all thresholds + rule table + restricted zones). Rules are developed on dev only.

Usage: python -m sentinel.evaluation --split dev [--out artifacts/evaluation/dev_run.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sentinel.config import POLICY, ROOT, Policy, policy_hash
from sentinel.ingestion import create_mission, step
from sentinel.repository import Repository, connect
from sentinel.rules import RESTRICTED_ZONES, is_night
from sentinel.simulator import list_scenarios

DEV_EXPECTATIONS = ROOT / "data" / "evaluation" / "dev_expectations.json"
HELDOUT_LABELS = ROOT / "data" / "evaluation" / "heldout_labels.json"
MANIFEST = ROOT / "data" / "evaluation" / "MANIFEST.sha256"
FREEZE = ROOT / "artifacts" / "evaluation" / "freeze.json"
HEALTH_RULES = frozenset({"battery_low", "battery_critical", "telemetry_interruption"})
LABEL_POLICY_ALIASES = {"demo-1", POLICY.version}  # D-021: frozen labels say demo-1 = policy-v1
TOLERANCE_S = 30.0  # one frame interval (predeclared, EVALUATION.md)


@dataclass(frozen=True)
class Pred:
    scenario_id: str
    rule_id: str
    at: datetime
    ref: str | None = None
    processing_ms: float | None = None
    zone: str | None = None  # part of the matching key; None for health rules (D-022)
    window: tuple[datetime, datetime] | None = None  # held-out labels: inclusive fire window


# ---- systems ------------------------------------------------------------------------------------


def run_stateful(
    scenario_id: str, split: str = "dev"
) -> tuple[list[Pred], Repository, str, list[float]]:
    repo = Repository(connect(Path(":memory:"), 512 * 1024 * 1024))
    repo.begin()
    mid = create_mission(repo, scenario_id, split).mission_id
    repo.commit()
    preds: list[Pred] = []
    step_ms: list[float] = []
    seen: set[str] = set()
    while True:
        t0 = time.perf_counter()
        res = step(repo, mid, 1, split)  # one frame per step: per-frame processing latency
        ms = (time.perf_counter() - t0) * 1000
        step_ms.append(ms)
        alerts, _ = repo.query_alerts(mid, limit=100)
        for a in alerts:
            if a.alert_id not in seen:
                seen.add(a.alert_id)
                ref = next((e.ref for e in reversed(a.evidence) if e.kind == "frame"), None)
                preds.append(Pred(scenario_id, a.rule_id, a.event_time, ref, ms, a.zone))
        if res.done:
            break
    return preds, repo, mid, step_ms


def _sig(attrs: dict[str, str], policy: Policy) -> tuple:
    return tuple((k, attrs[k]) for k in policy.repeat_visit_attributes if k in attrs)


def stateless_predictions(
    repo: Repository, mid: str, scenario_id: str, policy: Policy = POLICY
) -> list[Pred]:
    """Same perception records as the stateful run; every predicate is evaluated without memory."""
    tz = ZoneInfo(policy.timezone)
    out: list[Pred] = []
    obs = repo.observations(mid)
    flagged: set[tuple[str, str]] = set()  # at most one prediction per (rule, frame)

    def add(rule: str, at: datetime, ref: str | None, zone: str | None) -> None:
        if ref is None or (rule, ref) not in flagged:
            flagged.add((rule, ref or ""))
            out.append(Pred(scenario_id, rule, at, ref, zone=zone))

    entries: list = []
    for o in obs:
        text_zone = o.zone_source == "text"
        if (
            o.object_class == "person"
            and o.action != "exit"
            and o.zone == policy.loiter_zone
            and text_zone
            and is_night(o.captured_at, policy)
        ):
            add(
                "night_loitering", o.captured_at, o.frame_id, o.zone
            )  # each nighttime gate frame, no duration state
        if o.action == "enter" and o.zone in RESTRICTED_ZONES and text_zone:
            add("restricted_entry", o.captured_at, o.frame_id, o.zone)
        if o.object_class == "fire_smoke":
            add("fire_smoke", o.captured_at, o.frame_id, o.zone)
        if o.object_class == "vehicle" and o.action == "enter" and _sig(o.attributes, policy):
            day = o.captured_at.astimezone(tz).date()
            same = [e for e in entries if e[0] == (o.category, _sig(o.attributes, policy), day)]
            if (
                len(same) + 1 >= policy.repeat_visit_min_episodes
            ):  # counts entry observations, no episodes
                out.append(
                    Pred(
                        scenario_id, "repeat_vehicle_visit", o.captured_at, o.frame_id, zone=o.zone
                    )
                )
            entries.append(((o.category, _sig(o.attributes, policy), day), o))

    samples = repo.telemetry_until(mid, None, 1000)
    for s in samples:
        b = s.battery_percent
        if b is not None and b <= policy.battery_critical_pct:
            out.append(Pred(scenario_id, "battery_critical", s.observed_at))
        elif b is not None and b <= policy.battery_low_pct:
            out.append(Pred(scenario_id, "battery_low", s.observed_at))
    m = repo.get_mission(mid)
    # same order as ingestion: telemetry before a frame at the same timestamp
    times = sorted(
        [(s.observed_at, 0, None) for s in samples]
        + [(f.captured_at, 1, f.frame_id) for f in _frames(repo, mid)],
        key=lambda x: (x[0], x[1]),
    )
    last = m.started_at
    for at, kind, ref in times:
        if (at - last).total_seconds() > policy.telemetry_gap_s:
            out.append(
                Pred(scenario_id, "telemetry_interruption", at, ref)
            )  # every event inside the gap
        if kind == 0:
            last = at
    return out


def _frames(repo: Repository, mid: str):
    offset = 0
    while True:
        items, total = repo.query_frames(mid, limit=100, offset=offset)
        yield from (f for f in items if f.status != "late")
        offset += 100
        if offset >= total:
            return


# ---- scoring -----------------------------------------------------------------------------------


def _key(p: Pred) -> tuple:
    return (p.scenario_id, p.rule_id, p.zone)


def _ratio(a: int, b: int):
    return round(a / b, 4) if b else "n/a"


def _prf(tp: int, fp: int, fn: int) -> dict:
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = (
        round(2 * precision * recall / (precision + recall), 4)
        if isinstance(precision, float) and isinstance(recall, float) and precision + recall > 0
        else "n/a"
    )
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def score(preds: list[Pred], truths: list[Pred], tolerance_s: float = TOLERANCE_S) -> dict:
    """One-to-one greedy matching by (scenario, rule, zone), earliest first.

    A truth with a `window` matches predictions inside it (inclusive); otherwise within the tolerance.

    Zone is part of the key (D-022): an alert in the wrong zone is a FP plus a FN, not a TP.
    Health rules carry zone None on both sides.
    """
    matched: list[tuple[Pred, Pred]] = []
    used: set[int] = set()
    unmatched_preds: list[Pred] = []
    for p in sorted(preds, key=lambda x: (x.scenario_id, x.rule_id, str(x.zone), x.at)):
        best = None
        for i, t in enumerate(truths):
            if i in used or _key(t) != _key(p):
                continue
            d = abs((p.at - t.at).total_seconds())
            ok = t.window[0] <= p.at <= t.window[1] if t.window else d <= tolerance_s
            if ok and (best is None or d < best[1]):
                best = (i, d)
        if best is None:
            unmatched_preds.append(p)
        else:
            used.add(best[0])
            matched.append((p, truths[best[0]]))
    missed = [t for i, t in enumerate(truths) if i not in used]
    truth_keys = {_key(t) for t in truths}
    duplicates = sum(1 for p in unmatched_preds if _key(p) in truth_keys)
    rules = sorted({p.rule_id for p in preds} | {t.rule_id for t in truths})
    per_rule = {
        r: _prf(
            sum(1 for p, _ in matched if p.rule_id == r),
            sum(1 for p in unmatched_preds if p.rule_id == r),
            sum(1 for t in missed if t.rule_id == r),
        )
        for r in rules
    }
    return {
        **_prf(len(matched), len(unmatched_preds), len(missed)),
        "duplicates": duplicates,
        "per_rule": per_rule,
        "event_time_delay_s": [round((p.at - t.at).total_seconds(), 1) for p, t in matched],
        "processing_ms": [
            round(p.processing_ms, 2) for p, _ in matched if p.processing_ms is not None
        ],
        "false_positives": [
            f"{p.scenario_id} {p.rule_id} {p.zone or '-'} {p.at.isoformat()} {p.ref or ''}".strip()
            for p in unmatched_preds
        ],
        "missed": [
            f"{t.scenario_id} {t.rule_id} {t.zone or '-'} {t.at.isoformat()}" for t in missed
        ],
    }


def dev_truths() -> tuple[list[Pred], dict[str, int]]:
    exp = json.loads(DEV_EXPECTATIONS.read_text("utf-8"))
    truths = [
        Pred(sid, a["rule_id"], datetime.fromisoformat(a["at"]), a.get("frame"), zone=a.get("zone"))
        for sid, e in exp.items()
        if isinstance(e, dict) and "expected_alerts" in e
        for a in e["expected_alerts"]
    ]
    visits = {
        sid: e["vehicle_visits"]
        for sid, e in exp.items()
        if isinstance(e, dict) and "vehicle_visits" in e
    }
    return truths, visits


class LabelError(ValueError):
    """Held-out labels failed validation. Messages never contain label values."""


def _label_time(text: str, tz: ZoneInfo) -> datetime:
    t = datetime.fromisoformat(text)
    return t if t.tzinfo else t.replace(tzinfo=tz)


def load_heldout_truths(
    path: Path = HELDOUT_LABELS, scenario_ids: set[str] | None = None
) -> tuple[list[Pred], dict[str, int]]:
    """Labels -> truths. Written from key names and types only (D-028); no label values were read."""
    lab = json.loads(path.read_text("utf-8"))
    if lab.get("policy_version") not in LABEL_POLICY_ALIASES:
        raise LabelError("label policy_version is not policy-v1 or its demo-1 alias")
    key = set(lab["matching"]["key"])
    if not {"rule_id", "zone"} <= key:
        raise LabelError("label matching key does not include rule_id and zone")
    if scenario_ids is not None and set(lab["scenarios"]) != scenario_ids:
        raise LabelError("label scenarios differ from the scenario files")
    tz = ZoneInfo(lab["timezone"])
    truths: list[Pred] = []
    visits: dict[str, int] = {}
    for sid, sc in lab["scenarios"].items():
        visits[sid] = sc["expected_counts"]["vehicle_visits"]
        for a in sc["expected_alerts"]:
            if a["rule_id"] not in HEALTH_RULES and a["zone"] is None:
                raise LabelError("an object-rule alert has no zone")
            start, end = (_label_time(x, tz) for x in a["fire_window"])
            if not start <= end:
                raise LabelError("a fire window ends before it starts")
            truths.append(
                Pred(
                    sid,
                    a["rule_id"],
                    start + (end - start) / 2,
                    a["fire_frame"],
                    None,
                    a["zone"],
                    (start, end),
                )
            )
    return truths, visits


def _git(*args: str) -> str:
    return subprocess.run(  # noqa: S603 - offline tool; fixed git subcommands, no user input
        ["git", *args],  # noqa: S607 - git from PATH, as in scripts/check.sh
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def manifest_ok(manifest: Path = MANIFEST) -> bool:
    for line in manifest.read_text("utf-8").splitlines():
        if line.strip():
            digest, name = line.split(maxsplit=1)
            f = ROOT / name.lstrip("*")
            if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != digest:
                return False
    return True


def heldout_refusal(frozen_policy: str | None, freeze_path: Path = FREEZE) -> str | None:
    """Why a held-out run must not start, or None. Order: cheapest and most basic first."""
    if not freeze_path.is_file():
        return "freeze.json does not exist"
    rel = freeze_path.relative_to(ROOT).as_posix()
    try:
        _git("ls-files", "--error-unmatch", rel)
    except subprocess.CalledProcessError:
        return "freeze.json is not committed"
    if _git("status", "--porcelain"):
        return "working tree is not clean"
    freeze = json.loads(freeze_path.read_text("utf-8"))
    if _git("rev-parse", "HEAD:sentinel") != freeze.get("sentinel_tree"):
        return "sentinel/ tree hash differs from freeze.json"
    if policy_hash() != freeze.get("policy_hash") or frozen_policy != freeze.get("policy_hash"):
        return "policy hash differs from freeze.json or --frozen-policy"
    if not manifest_ok():
        return "label MANIFEST.sha256 check failed"
    return None


def run(split: str) -> dict:
    specs = list_scenarios(split)
    if split == "dev":
        truths, visits = dev_truths()
    else:
        truths, visits = load_heldout_truths(scenario_ids={s.scenario_id for s in specs})
    stateful: list[Pred] = []
    stateless: list[Pred] = []
    visit_err = {"stateful": 0, "stateless": 0}
    step_ms: list[float] = []
    for spec in specs:
        sid = spec.scenario_id
        p, repo, mid, ms = run_stateful(sid, split)
        step_ms += ms
        stateful += p
        stateless += stateless_predictions(repo, mid, sid)
        ev, _ = repo.query_events(mid, kind="visit", object_class="vehicle", limit=100)
        n_entry_obs = sum(
            1 for o in repo.observations(mid) if o.object_class == "vehicle" and o.action == "enter"
        )
        if sid in visits:
            visit_err["stateful"] += abs(len(ev) - visits[sid])
            visit_err["stateless"] += abs(n_entry_obs - visits[sid])
        repo.conn.close()
    step_ms.sort()
    return {
        "split": split,
        "label": (
            "development run on dev scenarios (not Experiment A)"
            if split == "dev"
            else "Experiment A held-out run (frozen policy, see freeze.json)"
        ),
        "policy_version": POLICY.version,
        "policy_hash": policy_hash(),
        "tolerance_s": TOLERANCE_S,
        "environment": {
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "platform": platform.platform(),
        },
        "truth_count": len(truths),
        "stateful": score(stateful, truths),
        "stateless": score(stateless, truths),
        "distinct_vehicle_visit_abs_error": visit_err,
        "per_frame_step_ms": {
            "n": len(step_ms),
            "p50": round(step_ms[len(step_ms) // 2], 2),
            "p95": round(step_ms[int(len(step_ms) * 0.95) - 1], 2),
            "max": round(step_ms[-1], 2),
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", choices=["dev", "heldout"], default="dev")
    ap.add_argument(
        "--frozen-policy", help="policy hash recorded when rules were frozen (required for heldout)"
    )
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if args.split == "heldout":
        if args.frozen_policy != policy_hash():
            print(
                "refused: held-out runs need --frozen-policy equal to the current policy hash",
                file=sys.stderr,
            )
            return 2
        why = heldout_refusal(args.frozen_policy)
        if why:
            print(f"refused: {why}", file=sys.stderr)
            return 2
    result = run(args.split)
    text = json.dumps(result, indent=2, default=str)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
