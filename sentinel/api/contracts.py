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


# ---- Phase 2: missions, replay, records -------------------------------------------------------

from pydantic import Field  # noqa: E402

from sentinel.schemas import (  # noqa: E402
    Alert,
    Event,
    Frame,
    Mission,
    MissionCounters,
    Observation,
    PropertyScene,
    SpatialSnapshot,
    Telemetry,
)

REQUEST_ID = r"^[A-Za-z0-9_-]{8,64}$"


class MissionCreate(BaseModel):
    scenario_id: str = Field(pattern=r"^[A-Z][0-9]{1,2}$")


class MissionSnapshot(BaseModel):
    mission: Mission
    counters: MissionCounters  # frames and telemetry counted separately (D-016)
    latest_telemetry: Telemetry | None  # None = no accepted sample yet (unknown, never zero)
    latest_frame_id: str | None
    deliveries_consumed: int
    deliveries_total: int
    frames_total: int  # frame deliveries in the scenario stream (any outcome)
    done: bool
    events_total: int
    alerts_total: int
    alerts_open: int


class ReplayStepRequest(BaseModel):
    request_id: str = Field(pattern=REQUEST_ID)
    expected_revision: int = Field(ge=0)
    frames: int = Field(default=1, ge=1, le=20)


class ReplayResetRequest(BaseModel):
    request_id: str = Field(pattern=REQUEST_ID)
    expected_revision: int = Field(ge=0)


class StepSummary(BaseModel):
    frames_processed: int
    telemetry_processed: int
    statuses: dict[str, int]


class ReplayResponse(BaseModel):
    request_id: str
    action: str  # step | reset
    step: StepSummary | None
    snapshot: MissionSnapshot


class FramePage(BaseModel):
    items: list[Frame]
    total: int
    limit: int
    offset: int


class FrameDetail(BaseModel):
    frame: Frame
    observations: list[Observation]
    image_url: str
    image_label: str


class EventPage(BaseModel):
    items: list[Event]
    total: int
    limit: int
    offset: int


class AlertPage(BaseModel):
    items: list[Alert]
    total: int
    limit: int
    offset: int


class DispatchRecord(BaseModel):
    status: str
    error: str | None


class AlertDetail(BaseModel):
    alert: Alert
    dispatches: list[DispatchRecord]


class SpatialResponse(BaseModel):
    scene: PropertyScene
    snapshot: SpatialSnapshot


# ---- analyst (Phase 3) ---------------------------------------------------------------------------


class AnalystQuery(BaseModel):
    model_config = {"extra": "forbid"}
    question: str = Field(min_length=1, max_length=500)
    request_id: str = Field(pattern=REQUEST_ID)


class EvidenceRef(BaseModel):
    kind: str  # frame | event | alert | track | telemetry | ref
    id: str
    at: str | None  # property-local time
    summary: str


class AnalystResponse(BaseModel):
    request_id: str
    question: str
    answer: str
    mode: str  # llm | deterministic
    provider: str | None  # anthropic | groq | None (deterministic); the model ID is never exposed
    fallback_reason: str | None
    retry_after_s: float | None
    evidence: list[EvidenceRef]
    citations_removed: list[str]
    truncated: bool
    rounds: int
    tool_calls: int
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float
    mission_revision: int


class SummaryResponse(BaseModel):
    sentence: str
    mode: str
    provider: str | None
    fallback_reason: str | None
    evidence: list[EvidenceRef]
    mission_revision: int
    cached: bool
