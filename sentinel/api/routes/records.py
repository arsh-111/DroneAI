"""Frames (index, detail, simulated image), events and alerts. Read-only, session-scoped, bounded."""

from __future__ import annotations

import hashlib
import re
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import AwareDatetime
from starlette.exceptions import HTTPException

from sentinel.api.contracts import (
    AlertDetail,
    AlertPage,
    DispatchRecord,
    EventPage,
    FrameDetail,
    FramePage,
)
from sentinel.api.dependencies import Session, get_session, require_mission
from sentinel.renderer import LABEL, RENDERER_VERSION
from sentinel.repository import MAX_KEYWORD_LEN, MAX_OFFSET, MAX_PAGE_LIMIT
from sentinel.schemas import FRAME_ID_PATTERN, EventKind, FrameStatus, Severity

router = APIRouter(prefix="/api/v1/missions/{mission_id}")
SessionDep = Annotated[Session, Depends(get_session)]
Limit = Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)]
Offset = Annotated[int, Query(ge=0, le=MAX_OFFSET)]
Token = Annotated[str | None, Query(pattern=r"^[a-z_]{1,32}$")]
Time = Annotated[AwareDatetime | None, Query()]


@router.get("/frames", response_model=FramePage)
def list_frames(
    mission_id: str,
    session: SessionDep,
    start: Time = None,
    end: Time = None,
    object_type: Token = None,
    zone: Token = None,
    keyword: Annotated[str | None, Query(max_length=MAX_KEYWORD_LEN)] = None,
    status: FrameStatus | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> FramePage:
    require_mission(mission_id, session)
    items, total = session.repo.query_frames(
        mission_id,
        start=start,
        end=end,
        keyword=keyword or None,
        status=status,
        object_type=object_type,
        zone=zone,
        limit=limit,
        offset=offset,
    )
    return FramePage(items=items, total=total, limit=limit, offset=offset)


def _frame_or_404(session: Session, mission_id: str, frame_id: str):
    require_mission(mission_id, session)
    frame = (
        session.repo.get_frame(mission_id, frame_id)
        if re.fullmatch(FRAME_ID_PATTERN, frame_id)
        else None
    )
    if frame is None:  # not ingested yet (or unknown): never render future frames
        raise HTTPException(404, "Frame not found")
    return frame


@router.get("/frames/{frame_id}", response_model=FrameDetail)
def get_frame(mission_id: str, frame_id: str, session: SessionDep) -> FrameDetail:
    frame = _frame_or_404(session, mission_id, frame_id)
    return FrameDetail(
        frame=frame,
        observations=session.repo.observations(mission_id, frame_id=frame_id, limit=200),
        image_url=f"/api/v1/missions/{mission_id}/frames/{frame_id}/image",
        image_label=LABEL,
    )


@router.get(
    "/frames/{frame_id}/image",
    response_class=Response,
    responses={
        200: {
            "content": {"image/png": {}},
            "description": "Simulated schematic, not camera footage",
        }
    },
)
def get_frame_image(
    mission_id: str, frame_id: str, request: Request, session: SessionDep
) -> Response:
    frame = _frame_or_404(session, mission_id, frame_id)
    m = require_mission(mission_id, session)
    etag = (
        '"'
        + hashlib.sha256(
            f"{m.scenario_id}|{m.property_version}|{RENDERER_VERSION}|{frame_id}".encode()
        ).hexdigest()[:20]
        + '"'
    )
    headers = {"Cache-Control": "private, max-age=3600", "ETag": etag}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    png = request.app.state.renders.get_or_render(
        m.scenario_id, m.property_version, frame, m.display_timezone
    )
    return Response(png, media_type="image/png", headers=headers)


@router.get("/events", response_model=EventPage)
def list_events(
    mission_id: str,
    session: SessionDep,
    kind: EventKind | None = None,
    zone: Token = None,
    object_type: Token = None,
    start: Time = None,
    end: Time = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> EventPage:
    require_mission(mission_id, session)
    items, total = session.repo.query_events(
        mission_id,
        kind=kind.value if kind else None,
        zone=zone,
        object_class=object_type,
        start=start,
        end=end,
        limit=limit,
        offset=offset,
    )
    return EventPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/alerts", response_model=AlertPage)
def list_alerts(
    mission_id: str,
    session: SessionDep,
    severity: Severity | None = None,
    rule_id: Token = None,
    zone: Token = None,
    status: Annotated[str | None, Query(pattern=r"^(open|resolved)$")] = None,
    start: Time = None,
    end: Time = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> AlertPage:
    require_mission(mission_id, session)
    items, total = session.repo.query_alerts(
        mission_id,
        severity=severity.value if severity else None,
        rule_id=rule_id,
        zone=zone,
        status=status,
        start=start,
        end=end,
        limit=limit,
        offset=offset,
    )
    return AlertPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/alerts/{alert_id}", response_model=AlertDetail)
def get_alert(mission_id: str, alert_id: str, session: SessionDep) -> AlertDetail:
    require_mission(mission_id, session)
    alert = session.repo.get_alert(mission_id, alert_id) if len(alert_id) <= 64 else None
    if alert is None:
        raise HTTPException(404, "Alert not found")
    return AlertDetail(
        alert=alert,
        dispatches=[
            DispatchRecord(status=r["status"], error=r["error"])
            for r in session.repo.dispatches(alert_id)
        ],
    )
