"""Analyst Q&A and one-sentence summary. Session-owned missions only; bounded inputs.

Handlers are sync (FastAPI runs them in its threadpool), so a provider call never blocks the event
loop. No database transaction is open while a provider is called; the turn is written afterwards.
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from sentinel.agent import STATIC_REASONS, LLMRuntime, answer
from sentinel.api.contracts import AnalystQuery, AnalystResponse, EvidenceRef, SummaryResponse
from sentinel.api.dependencies import (
    Session,
    check_origin,
    get_session,
    mission_lock,
    require_mission,
)
from sentinel.prompts import SUMMARY_QUESTION

router = APIRouter(prefix="/api/v1")
log = logging.getLogger("sentinel.api.analyst")
SessionDep = Annotated[Session, Depends(get_session)]


def _log(rid: str, kind: str, r) -> None:
    # No question text, answer, key or model ID in logs.
    log.info(
        "%s request_id=%s mode=%s provider=%s reason=%s rounds=%d tools=%d in=%s out=%s ms=%.0f",
        kind, rid, r.mode, r.provider, r.fallback_reason, r.rounds, r.tool_calls,
        r.input_tokens, r.output_tokens, r.latency_ms,
    )  # fmt: skip


@router.post(
    "/missions/{mission_id}/analyst/query",
    response_model=AnalystResponse,
    dependencies=[Depends(check_origin)],
)
def analyst_query(
    mission_id: str, body: AnalystQuery, request: Request, session: SessionDep
) -> AnalystResponse:
    mission = require_mission(mission_id, session)
    rt: LLMRuntime = request.app.state.llm
    repo = session.repo
    with mission_lock(request, session.sid, mission_id, purpose="analyst"):
        r = answer(repo, mission, body.question, rt)
        repo.begin()
        try:
            repo.add_turn(mission_id, body.question, r.answer, r.mode, r.provider,
                          r.referenced_ids, rt.limits.recent_messages)  # fmt: skip
            repo.commit()
        except Exception:
            repo.rollback()
            raise
    _log(request.state.request_id, "analyst", r)
    return AnalystResponse(
        request_id=body.request_id,
        question=body.question,
        answer=r.answer,
        mode=r.mode,
        provider=r.provider,
        fallback_reason=r.fallback_reason,
        retry_after_s=r.retry_after_s,
        evidence=[EvidenceRef(**e) for e in r.evidence],
        citations_removed=r.citations_removed,
        truncated=r.truncated,
        rounds=r.rounds,
        tool_calls=r.tool_calls,
        input_tokens=r.input_tokens,
        output_tokens=r.output_tokens,
        latency_ms=r.latency_ms,
        mission_revision=mission.revision,
    )


@router.get("/missions/{mission_id}/summary", response_model=SummaryResponse)
def mission_summary(mission_id: str, request: Request, session: SessionDep) -> SummaryResponse:
    """Cached per mission revision; reset clears the cache (and bumps the revision)."""
    mission = require_mission(mission_id, session)
    repo = session.repo
    cached = repo.cached_summary(mission_id, mission.revision)
    if cached is not None:
        return SummaryResponse.model_validate_json(cached).model_copy(update={"cached": True})
    rt: LLMRuntime = request.app.state.llm
    with mission_lock(request, session.sid, mission_id, purpose="analyst"):
        r = answer(repo, mission, SUMMARY_QUESTION, rt, summary=True)
    _log(request.state.request_id, "summary", r)
    out = SummaryResponse(
        sentence=r.answer,
        mode=r.mode,
        provider=r.provider,
        fallback_reason=r.fallback_reason,
        evidence=[EvidenceRef(**e) for e in r.evidence],
        mission_revision=mission.revision,
        cached=False,
    )
    # Transient fallbacks (busy, rate_limited, ...) are not cached, so a later call can use the LLM.
    if r.mode == "llm" or r.fallback_reason in STATIC_REASONS:
        repo.begin()
        repo.save_summary(mission_id, mission.revision, out.model_dump_json())
        repo.commit()
    return out
