"""API response DTOs (kept aligned with frontend/src/lib/api/client.ts)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class ScenarioSummary(BaseModel):
    scenario_id: str
    title: str
    timezone: str
    start: datetime
    end: datetime
    frame_count: int
    telemetry_count: int


class ScenarioList(BaseModel):
    scenarios: list[ScenarioSummary]
