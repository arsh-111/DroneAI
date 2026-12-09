"""Validation, synchronization and replay of runtime inputs (frames + telemetry streams).

Rules (docs/ARCHITECTURE.md §8): invalid input is recorded with a reason; exact duplicates are
idempotent; conflicting duplicates are rejected; frames older than the processed watermark are
kept with status `late` and excluded from online state; telemetry is matched within ±10 s and is
otherwise unknown (never zero).
"""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field

from pydantic import ValidationError

from sentinel import pipeline
from sentinel.alerts import AlertSink, dispatch_pending
from sentinel.config import POLICY
from sentinel.repository import Repository
from sentinel.schemas import FrameIn, FrameStatus, Mission, Telemetry, TelemetryIn
from sentinel.simulator import deliveries, load_scenario
from sentinel.spatial import PROPERTY, ZONE_IDS

MAX_TELEMETRY_SKEW_S = POLICY.telemetry_max_skew_s
MAX_BATCH_FRAMES = 20


def _reason(e: ValidationError) -> str:
    err = e.errors()[0]  # field path + message only; never echo the input value
    return f"invalid {'.'.join(str(x) for x in err['loc']) or 'record'}: {err['msg']}"


def ingest_telemetry(
    repo: Repository, mission_id: str, raw: dict, mission: Mission | None = None
) -> str:
    try:
        t = TelemetryIn.model_validate(raw)
    except ValidationError as e:
        repo.reject(mission_id, "telemetry", None, _reason(e), raw)
        return "rejected"
    if t.zone is not None and t.zone not in ZONE_IDS:
        repo.reject(mission_id, "telemetry", None, "invalid zone: not in property scene", raw)
        return "rejected"
    existing = repo.find_telemetry_at(mission_id, t.observed_at)
    if existing is not None:
        if existing.model_dump(exclude={"sample_id"}) == t.model_dump():
            repo.bump_duplicate(mission_id, "telemetry")
            return "duplicate"
        repo.reject(
            mission_id, "telemetry", t.observed_at.isoformat(), "conflicting duplicate sample", raw
        )
        return "rejected"
    sample_id = repo.insert_telemetry(mission_id, t)
    mission = mission or repo.get_mission(mission_id)
    pipeline.on_telemetry(repo, mission, Telemetry(sample_id=sample_id, **t.model_dump()))
    return "accepted"


def ingest_frame(
    repo: Repository, mission_id: str, raw: dict, mission: Mission | None = None
) -> str:
    ref = raw.get("frame_id") if isinstance(raw.get("frame_id"), str) else None
    try:
        f = FrameIn.model_validate(raw)
    except ValidationError as e:
        repo.reject(mission_id, "frame", ref[:64] if ref else None, _reason(e), raw)
        return "rejected"
    existing = repo.get_frame(mission_id, f.frame_id)
    if existing is not None:
        same = (
            existing.captured_at == f.captured_at and existing.raw_description == f.raw_description
        )
        if same:
            repo.bump_duplicate(mission_id, "frame")
            return "duplicate"
        repo.reject(mission_id, "frame", f.frame_id, "conflicting duplicate frame_id", raw)
        return "rejected"
    watermark = repo.processed_watermark(mission_id)
    late = watermark is not None and f.captured_at < watermark
    match = repo.nearest_telemetry(mission_id, f.captured_at, MAX_TELEMETRY_SKEW_S)
    repo.insert_frame(
        mission_id,
        f.frame_id,
        f.captured_at,
        f.raw_description,
        FrameStatus.late if late else FrameStatus.accepted,
        f"captured before processed watermark {watermark.isoformat()}" if late else None,
        match[0].sample_id if match else None,
        match[1] if match else None,
    )
    if late:
        return "late"
    mission = mission or repo.get_mission(mission_id)
    status = pipeline.on_frame(
        repo, mission, f.frame_id, f.captured_at, f.raw_description, match[0] if match else None
    )
    return status.value


def create_mission(repo: Repository, scenario_id: str, split: str = "dev") -> Mission:
    """The API only ever uses split="dev"; held-out scenarios are replayed by evaluation code."""
    spec = load_scenario(scenario_id, split)
    mission = Mission(
        mission_id=secrets.token_urlsafe(16),
        scenario_id=spec.scenario_id,
        property_id=spec.property_id,
        property_version=spec.property_version,
        display_timezone=spec.timezone,
        started_at=spec.start,
        ended_at=spec.end,
        policy_version=POLICY.version,
        revision=0,
        cursor=0,
    )
    if (spec.property_id, spec.property_version) != (PROPERTY.property_id, PROPERTY.version):
        raise ValueError("scenario references an unknown property version")
    repo.create_mission(mission)
    return mission


@dataclass
class StepResult:
    frames_processed: int = 0
    telemetry_processed: int = 0
    statuses: dict[str, int] = field(default_factory=dict)
    cursor: int = 0
    revision: int = 0
    done: bool = False


def advance(repo: Repository, mission: Mission, frames: int, split: str = "dev") -> StepResult:
    """Consume the next `frames` frame deliveries (plus all telemetry delivered before them).

    The caller owns the transaction. One step unit = one frame delivery of any outcome; telemetry
    is consumed in delivery order and never counted as a frame (D-016).
    """
    if not 1 <= frames <= MAX_BATCH_FRAMES:
        raise ValueError(f"frames must be 1..{MAX_BATCH_FRAMES}")
    stream = deliveries(mission.scenario_id, split)
    res = StepResult(cursor=mission.cursor)
    while res.cursor < len(stream) and res.frames_processed < frames:
        rec = json.loads(stream[res.cursor])
        if rec["kind"] == "telemetry":
            status = ingest_telemetry(repo, mission.mission_id, rec["payload"], mission)
            res.telemetry_processed += 1
        else:
            status = ingest_frame(repo, mission.mission_id, rec["payload"], mission)
            res.frames_processed += 1
        key = f"{rec['kind']}:{status}"
        res.statuses[key] = res.statuses.get(key, 0) + 1
        res.cursor += 1
    res.revision = repo.set_progress(mission.mission_id, res.cursor)
    res.done = res.cursor >= len(stream)
    return res


def step(
    repo: Repository,
    mission_id: str,
    frames: int,
    split: str = "dev",
    sink: AlertSink | None = None,
) -> StepResult:
    """One atomic replay step (all derived records in the same transaction), then local dispatch."""
    if not 1 <= frames <= MAX_BATCH_FRAMES:
        raise ValueError(f"frames must be 1..{MAX_BATCH_FRAMES}")
    repo.begin()
    try:
        mission = repo.get_mission(mission_id)
        if mission is None:
            raise KeyError(mission_id)
        res = advance(repo, mission, frames, split)
        repo.commit()
    except Exception:
        repo.rollback()
        raise
    if sink is not None:
        dispatch_pending(repo, mission_id, sink)
    return res
