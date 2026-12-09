"""Per-event processing inside the replay step's transaction (ARCHITECTURE §8).

Frame (accepted, not late): telemetry-gap check -> expire episodes -> perception -> observations
-> association -> observation rules. Telemetry sample (accepted): battery + gap-recovery rules.
Late frames are stored but never reach this module, so online state is never rewound.
"""

from __future__ import annotations

from datetime import datetime

from sentinel import memory, rules
from sentinel.config import POLICY, Policy
from sentinel.perception import extract
from sentinel.repository import Repository
from sentinel.schemas import ExtractionMode, FrameStatus, Mission, Observation, Telemetry


def on_telemetry(
    repo: Repository, mission: Mission, sample: Telemetry, policy: Policy = POLICY
) -> None:
    rules.check_telemetry_gap(
        repo,
        mission.mission_id,
        sample.observed_at,
        fresh_sample=sample,
        frame_id=None,
        mission_start=mission.started_at,
        policy=policy,
    )
    rules.check_battery(repo, mission.mission_id, sample, policy)


def on_frame(
    repo: Repository,
    mission: Mission,
    frame_id: str,
    captured_at: datetime,
    text: str,
    telemetry: Telemetry | None,
    policy: Policy = POLICY,
) -> FrameStatus:
    mid = mission.mission_id
    rules.check_telemetry_gap(
        repo,
        mid,
        captured_at,
        fresh_sample=None,
        frame_id=frame_id,
        mission_start=mission.started_at,
        policy=policy,
    )
    memory.expire(repo, mid, captured_at, policy)
    try:
        result = extract(text)
    except Exception as e:  # noqa: BLE001 - a parser failure must never drop the frame
        repo.set_frame_status(
            mid, frame_id, FrameStatus.extraction_failed, f"extraction failed: {type(e).__name__}"
        )
        return FrameStatus.extraction_failed
    if result.notes:
        repo.set_frame_status(
            mid, frame_id, FrameStatus.accepted, "; ".join(sorted(set(result.notes)))
        )
    observations = []
    for i, e in enumerate(result.observations):
        if e.zone is not None:
            zone, source = e.zone, "text"
        elif telemetry is not None and telemetry.zone is not None:
            zone, source = telemetry.zone, "telemetry"  # display/search only (D-020)
        else:
            zone, source = None, None
        o = Observation(
            observation_id=f"{frame_id}-o{i + 1}",
            mission_id=mid,
            frame_id=frame_id,
            captured_at=captured_at,
            object_class=e.object_class,
            category=e.category,
            attributes=e.attributes,
            action=e.action,
            zone=zone,
            zone_source=source,
            evidence_text=e.evidence_text[:500],
            extraction_mode=ExtractionMode.deterministic,
            uncertainty=e.uncertainty,
        )
        repo.insert_observation(o)
        observations.append(o)
    for o, track, is_new in memory.associate(repo, mid, observations, policy):
        if track is None:
            continue
        rules.check_loitering(repo, mid, o, track, policy)
        rules.check_restricted_entry(repo, mid, o, track, policy)
        rules.check_fire_smoke(repo, mid, o, track, policy)
        if is_new:
            rules.check_repeat_visit(repo, mid, track, policy)
    return FrameStatus.accepted
