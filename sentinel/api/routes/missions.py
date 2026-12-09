"""Missions, replay step/reset and the spatial snapshot. Every route checks session ownership."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime
from starlette.exceptions import HTTPException

from sentinel.alerts import dispatch_pending
from sentinel.api.contracts import (
    MissionCreate,
    MissionSnapshot,
    ReplayResetRequest,
    ReplayResponse,
    ReplayStepRequest,
    SpatialResponse,
    StepSummary,
)
from sentinel.api.dependencies import (
    Session,
    check_origin,
    get_session,
    mission_lock,
    require_mission,
)
from sentinel.ingestion import advance, create_mission
from sentinel.repository import Repository
from sentinel.schemas import SpatialSnapshot
from sentinel.simulator import deliveries, load_scenario
from sentinel.spatial import PROPERTY

router = APIRouter(prefix="/api/v1")
MAX_MISSIONS_PER_SESSION = 20
KEEP_REPLAY_RESPONSES = 100
TRAIL_LIMIT = 500


class StaleRevision(Exception):
    def __init__(self, snapshot: MissionSnapshot):
        self.snapshot = snapshot


def build_snapshot(repo: Repository, mission_id: str) -> MissionSnapshot:
    m = repo.get_mission(mission_id)
    if m is None:
        raise HTTPException(404, "Mission not found")
    stream = deliveries(m.scenario_id)
    counters = repo.counters(mission_id)
    latest = repo.telemetry_until(mission_id, None, 1)
    last = repo.conn.execute(
        "SELECT frame_id FROM frames WHERE mission_id = ? AND status != 'late'"
        " ORDER BY captured_at_utc DESC, frame_id DESC LIMIT 1",
        (mission_id,),
    ).fetchone()
    _, events_total = repo.query_events(mission_id, limit=1)
    _, alerts_total = repo.query_alerts(mission_id, limit=1)
    _, alerts_open = repo.query_alerts(mission_id, status="open", limit=1)
    return MissionSnapshot(
        mission=m,
        counters=counters,
        latest_telemetry=latest[-1] if latest else None,
        latest_frame_id=last[0] if last else None,
        deliveries_consumed=m.cursor,
        deliveries_total=len(stream),
        frames_total=sum(1 for r in stream if json.loads(r)["kind"] == "frame"),
        done=m.cursor >= len(stream),
        events_total=events_total,
        alerts_total=alerts_total,
        alerts_open=alerts_open,
    )


SessionDep = Annotated[Session, Depends(get_session)]


@router.post(
    "/missions",
    status_code=201,
    response_model=MissionSnapshot,
    dependencies=[Depends(check_origin)],
)
def post_mission(body: MissionCreate, session: SessionDep) -> MissionSnapshot:
    try:
        load_scenario(body.scenario_id, "dev")  # held-out scenarios are never exposed
    except (KeyError, FileNotFoundError):
        raise HTTPException(404, "Scenario not found") from None
    repo = session.repo
    if repo.conn.execute("SELECT COUNT(*) FROM missions").fetchone()[0] >= MAX_MISSIONS_PER_SESSION:
        raise HTTPException(409, "Mission limit for this session reached")
    repo.begin()
    try:
        mission = create_mission(repo, body.scenario_id, "dev")
        repo.commit()
    except Exception:
        repo.rollback()
        raise
    return build_snapshot(repo, mission.mission_id)


@router.get("/missions/{mission_id}", response_model=MissionSnapshot)
def get_mission(mission_id: str, session: SessionDep) -> MissionSnapshot:
    require_mission(mission_id, session)
    return build_snapshot(session.repo, mission_id)


def _replay(
    request: Request, session: Session, mission_id: str, request_id: str, expected: int, op
) -> ReplayResponse:
    require_mission(mission_id, session)
    repo = session.repo
    with mission_lock(request, session.sid, mission_id):
        repo.begin()
        try:
            stored = repo.replay_response(mission_id, request_id)
            if stored is not None:  # idempotent retry: same answer, no second side effect
                repo.rollback()
                return ReplayResponse.model_validate_json(stored)
            mission = repo.get_mission(mission_id)
            if mission.revision != expected:
                snap = build_snapshot(repo, mission_id)
                repo.rollback()
                raise StaleRevision(snap)
            response = op(repo, mission)
            repo.save_replay_response(
                mission_id, request_id, response.model_dump_json(), KEEP_REPLAY_RESPONSES
            )
            repo.commit()
        except Exception:
            repo.rollback()
            raise
        dispatch_pending(repo, mission_id, request.app.state.sink)  # strictly after commit
    return response


@router.post(
    "/missions/{mission_id}/replay/step",
    response_model=ReplayResponse,
    dependencies=[Depends(check_origin)],
)
def replay_step(
    mission_id: str, body: ReplayStepRequest, request: Request, session: SessionDep
) -> ReplayResponse:
    def op(repo: Repository, mission) -> ReplayResponse:
        res = advance(repo, mission, body.frames)
        return ReplayResponse(
            request_id=body.request_id,
            action="step",
            step=StepSummary(
                frames_processed=res.frames_processed,
                telemetry_processed=res.telemetry_processed,
                statuses=res.statuses,
            ),
            snapshot=build_snapshot(repo, mission_id),
        )

    return _replay(request, session, mission_id, body.request_id, body.expected_revision, op)


@router.post(
    "/missions/{mission_id}/replay/reset",
    response_model=ReplayResponse,
    dependencies=[Depends(check_origin)],
)
def replay_reset(
    mission_id: str, body: ReplayResetRequest, request: Request, session: SessionDep
) -> ReplayResponse:
    def op(repo: Repository, mission) -> ReplayResponse:
        repo.reset_mission(mission_id)  # bumps the revision: stale responses can't repopulate state
        return ReplayResponse(
            request_id=body.request_id,
            action="reset",
            step=None,
            snapshot=build_snapshot(repo, mission_id),
        )

    return _replay(request, session, mission_id, body.request_id, body.expected_revision, op)


@router.get("/missions/{mission_id}/spatial", response_model=SpatialResponse)
def get_spatial(
    mission_id: str, session: SessionDep, at: Annotated[AwareDatetime | None, Query()] = None
) -> SpatialResponse:
    """Committed data only. `at` (inspection cursor) is clamped to the processed watermark: no future data."""
    m = require_mission(mission_id, session)
    repo = session.repo
    counters = repo.counters(mission_id)
    wm = counters.processed_watermark
    cutoff: datetime | None = at
    if cutoff is not None and (wm is None or cutoff > wm):
        cutoff = wm
    alerts, _ = repo.query_alerts(mission_id, end=cutoff, limit=100)
    trail = (
        repo.telemetry_until(mission_id, cutoff, TRAIL_LIMIT)
        if (at is None or cutoff is not None)
        else []
    )
    return SpatialResponse(
        scene=PROPERTY,
        snapshot=SpatialSnapshot(
            mission_id=mission_id,
            revision=m.revision,
            processed_watermark=wm,
            inspection_time=cutoff,
            trail=trail,
            incident_refs=[
                {
                    "alert_id": a.alert_id,
                    "rule_id": a.rule_id,
                    "severity": a.severity.value,
                    "zone": a.zone,
                    "location": "Approximate zone location" if a.zone else None,
                }
                for a in alerts
            ],
        ),
    )
