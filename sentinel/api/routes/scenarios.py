from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends

from sentinel.api.contracts import ScenarioList, ScenarioSummary
from sentinel.api.dependencies import Session, get_session
from sentinel.simulator import deliveries, list_scenarios

router = APIRouter(prefix="/api/v1")


@lru_cache(maxsize=1)
def _summaries() -> tuple[ScenarioSummary, ...]:
    out = []
    for spec in list_scenarios("dev"):  # held-out scenarios are evaluation inputs, never listed
        kinds = [json.loads(r)["kind"] for r in deliveries(spec.scenario_id)]
        out.append(
            ScenarioSummary(
                scenario_id=spec.scenario_id,
                title=spec.title,
                timezone=spec.timezone,
                start=spec.start,
                end=spec.end,
                frame_count=kinds.count("frame"),
                telemetry_count=kinds.count("telemetry"),
            )
        )
    return tuple(out)


@router.get("/scenarios", response_model=ScenarioList)
def get_scenarios(session: Annotated[Session, Depends(get_session)]) -> ScenarioList:
    # The session dependency issues the viewer cookie on first contact.
    return ScenarioList(scenarios=list(_summaries()))
