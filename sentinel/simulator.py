"""Expands a scenario file into a deterministic, delivery-ordered stream of runtime inputs.

Output records are exactly {"kind": "frame"|"telemetry", "payload": {...}} with JSON-safe values.
Scenario files are runtime inputs only; evaluation labels are kept elsewhere and never read here.
"""

from __future__ import annotations

import json
import math
import random
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from sentinel.config import ROOT
from sentinel.schemas import ScenarioFrameSpec, ScenarioSpec
from sentinel.spatial import PROPERTY, enu_to_wgs84, zone_at

SCENARIO_DIR = ROOT / "data" / "scenarios"
PATROL_ALTITUDE_M = 35.0
PATROL_SPEED_MPS = 4.0
# Closed patrol loop in ENU meters (dock -> gate -> driveway -> garage -> warehouse -> fence -> dock).
PATROL_PATH = [
    PROPERTY.dock_enu,
    (100, 6),
    (100, 40),
    (126, 67),
    (55, 95),
    (10, 130),
    (190, 130),
    (190, 10),
]
STALE_SHIFT_S = 25  # a "stale" sample is time-stamped 25 s before its frame (> 10 s skew)
INVALID_BATTERY = 140.0  # out of range on purpose -> rejected at ingestion


def scenario_path(scenario_id: str, split: str = "dev") -> Path:
    matches = sorted((SCENARIO_DIR / split).glob(f"{scenario_id}_*.json"))
    if len(matches) != 1:
        raise KeyError(scenario_id)
    return matches[0]


@lru_cache(maxsize=64)
def load_scenario(scenario_id: str, split: str = "dev") -> ScenarioSpec:
    return ScenarioSpec.model_validate_json(scenario_path(scenario_id, split).read_text("utf-8"))


def list_scenarios(split: str = "dev") -> list[ScenarioSpec]:
    return [
        load_scenario(p.name.split("_", 1)[0], split)
        for p in sorted((SCENARIO_DIR / split).glob("*.json"))
    ]


def frame_id(spec: ScenarioSpec, at: datetime) -> str:
    return f"{spec.scenario_id}-{at.astimezone(ZoneInfo(spec.timezone)):%m%d-%H%M%S}"


def _patrol_position(elapsed_s: float) -> tuple[float, float, float]:
    """(east, north, heading_deg) along the closed patrol loop at constant speed."""
    segs = list(zip(PATROL_PATH, PATROL_PATH[1:] + PATROL_PATH[:1], strict=True))
    lengths = [math.dist(a, b) for a, b in segs]
    d = (elapsed_s * PATROL_SPEED_MPS) % sum(lengths)
    for (a, b), length in zip(segs, lengths, strict=True):
        if d <= length:
            f = d / length
            heading = math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360
            return a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), heading
        d -= length
    raise AssertionError("unreachable")


def _in_any(t: datetime, ranges) -> tuple[datetime, datetime] | None:
    return next(((a, b) for a, b in ranges if a <= t <= b), None)


def _telemetry(spec: ScenarioSpec, t: datetime) -> dict:
    window = _in_any(t, spec.patrol_windows)
    if window:
        e, n, heading = _patrol_position((t - window[0]).total_seconds())
        alt, state = PATROL_ALTITUDE_M, "patrolling"
    else:
        (e, n), heading, alt, state = PROPERTY.dock_enu, None, 0.0, "docked"
    lon, lat, _ = enu_to_wgs84(e, n, alt)
    battery = (
        [v for at, v in spec.battery if at <= t][-1]
        if spec.battery[0][0] <= t
        else spec.battery[0][1]
    )
    return {
        "observed_at": t.isoformat(),
        "lat": round(lat, 7),
        "lon": round(lon, 7),
        "altitude_m": round(alt, 1),
        "heading_deg": None if heading is None else round(heading, 1),
        "battery_percent": battery,
        "zone": zone_at(e, n),
        "drone_state": state,
    }


def expand(spec: ScenarioSpec) -> list[dict]:
    """Deterministic for a given spec (seeded filler choice; no wall clock)."""
    rng = random.Random(spec.seed)  # noqa: S311 - reproducible simulation, not security
    cadence = timedelta(seconds=spec.cadence_s)
    half = spec.cadence_s / 2
    items: list[tuple[datetime, int, int, dict]] = []  # (sort time, kind rank, seq, record)
    seq = 0

    def add(t: datetime, rank: int, record: dict) -> None:
        nonlocal seq
        items.append((t, rank, seq, record))
        seq += 1

    key_by_sample: dict[datetime, ScenarioFrameSpec] = {}
    for k in spec.frames:
        if k.telemetry:
            grid = spec.start + cadence * round((k.at - spec.start) / cadence)
            key_by_sample[grid] = k

    t = spec.start
    while t <= spec.end:
        if not _in_any(t, spec.telemetry_missing):
            sample = _telemetry(spec, t)
            anomaly = key_by_sample.get(t)
            if anomaly and anomaly.telemetry == "stale":
                stamped = t - timedelta(seconds=STALE_SHIFT_S)
                sample["observed_at"] = stamped.isoformat()
                add(stamped, 0, {"kind": "telemetry", "payload": sample})
            else:
                if anomaly and anomaly.telemetry == "invalid":
                    sample["battery_percent"] = INVALID_BATTERY
                add(t, 0, {"kind": "telemetry", "payload": sample})
        t += cadence

    for a, b in spec.patrol_windows:
        t = a
        while t <= b:
            if not any(abs((k.at - t).total_seconds()) <= half for k in spec.frames):
                text = rng.choice(spec.filler)
                add(t, 1, {"kind": "frame", "payload": _frame(spec, t, text)})
            t += cadence

    for k in spec.frames:
        payload = _frame(spec, k.at, k.text)
        if k.invalid == "naive_timestamp":
            payload["captured_at"] = (
                k.at.astimezone(ZoneInfo(spec.timezone)).replace(tzinfo=None).isoformat()
            )
        when, rank = (k.at + timedelta(seconds=k.late_by_s), 2) if k.late_by_s else (k.at, 1)
        add(when, rank, {"kind": "frame", "payload": payload})
        if k.duplicate:
            add(when, rank, {"kind": "frame", "payload": dict(payload)})
        if k.conflict_text is not None:
            add(
                when,
                rank,
                {"kind": "frame", "payload": {**payload, "raw_description": k.conflict_text}},
            )

    items.sort(key=lambda x: (x[0], x[1], x[2]))
    return [rec for *_, rec in items]


def _frame(spec: ScenarioSpec, at: datetime, text: str) -> dict:
    return {"frame_id": frame_id(spec, at), "captured_at": at.isoformat(), "raw_description": text}


@lru_cache(maxsize=64)
def deliveries(scenario_id: str, split: str = "dev") -> tuple[str, ...]:
    """Cached, immutable (JSON strings) delivery stream for a scenario."""
    return tuple(json.dumps(r, sort_keys=True) for r in expand(load_scenario(scenario_id, split)))
