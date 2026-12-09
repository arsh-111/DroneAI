"""Typed data contracts (docs/ARCHITECTURE.md §2). Timestamps must carry a UTC offset."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Severity(StrEnum):
    INFO = "INFO"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class FrameStatus(StrEnum):
    accepted = "accepted"
    extraction_failed = "extraction_failed"
    late = "late"


class InputKind(StrEnum):
    frame = "frame"
    telemetry = "telemetry"


class DroneState(StrEnum):
    docked = "docked"
    patrolling = "patrolling"
    returning = "returning"
    unknown = "unknown"


class TrackState(StrEnum):
    active = "active"
    closed = "closed"


class EventKind(StrEnum):
    presence = "presence"
    entry = "entry"
    exit = "exit"
    visit = "visit"


class ExtractionMode(StrEnum):
    deterministic = "deterministic"
    llm = "llm"
    fallback = "fallback"


class DispatchStatus(StrEnum):
    pending = "pending"
    delivered = "delivered"
    failed = "failed"


# ---- runtime inputs (untrusted; validated at ingestion) ---------------------------------------

FRAME_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
ZONE_PATTERN = r"^[a-z_]{1,32}$"


class TelemetryIn(Strict):
    observed_at: AwareDatetime
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    altitude_m: float | None = Field(default=None, ge=-10, le=500)  # above synthetic ground
    heading_deg: float | None = Field(default=None, ge=0, lt=360)
    battery_percent: float | None = Field(default=None, ge=0, le=100)
    zone: str | None = Field(default=None, pattern=ZONE_PATTERN)
    drone_state: DroneState = DroneState.unknown


class FrameIn(Strict):
    frame_id: str = Field(pattern=FRAME_ID_PATTERN)
    captured_at: AwareDatetime
    raw_description: str = Field(max_length=2000)


# ---- stored / API records ----------------------------------------------------------------------


class Telemetry(TelemetryIn):
    sample_id: int


class Frame(Strict):
    mission_id: str
    frame_id: str
    captured_at: datetime
    raw_description: str
    status: FrameStatus
    status_reason: str | None = None
    telemetry: Telemetry | None = None  # None = unknown (missing or skew > 10 s), never zero


class Mission(Strict):
    mission_id: str
    scenario_id: str
    property_id: str
    property_version: int
    display_timezone: str
    started_at: datetime
    ended_at: datetime | None
    simulated: bool = True
    policy_version: str
    revision: int
    cursor: int  # number of delivered inputs (frames + telemetry) consumed, in delivery order


class MissionCounters(Strict):
    """Frames and telemetry are always counted separately (D-016)."""

    frames_accepted: int
    frames_late: int
    frames_duplicate_ignored: int
    frames_rejected: int
    telemetry_accepted: int
    telemetry_duplicate_ignored: int
    telemetry_rejected: int
    processed_watermark: datetime | None  # latest captured_at among accepted frames
    telemetry_watermark: datetime | None  # latest observed_at among accepted telemetry


# ---- property geometry ------------------------------------------------------------------------


class Anchor(Strict):
    lon: float
    lat: float
    ground_ellipsoid_h_m: float


class Building(Strict):
    building_id: str
    name: str
    footprint_enu: list[tuple[float, float]]
    height_m: float


class Zone(Strict):
    zone_id: str
    name: str
    restricted: bool
    polygon_enu: list[tuple[float, float]]


class PropertyScene(Strict):
    property_id: str
    version: int
    synthetic: bool = True
    anchor: Anchor
    buildings: list[Building]
    zones: list[Zone]
    dock_enu: tuple[float, float]


class SpatialSnapshot(Strict):
    mission_id: str
    revision: int
    processed_watermark: datetime | None
    inspection_time: datetime | None
    trail: list[Telemetry]
    incident_refs: list[dict[str, str | None]]


# ---- Phase 2 contracts (defined now, populated later) ----------------------------------------


class ObjectClass(StrEnum):
    person = "person"
    vehicle = "vehicle"
    animal = "animal"
    package = "package"
    fire_smoke = "fire_smoke"


class Observation(Strict):
    observation_id: str
    mission_id: str
    frame_id: str
    captured_at: datetime
    object_class: ObjectClass
    category: str  # e.g. truck / van / car / vehicle / person / smoke / fire
    attributes: dict[str, str]  # only attributes stated in the text; unknown = absent
    action: str | None  # enter / exit / stand / walk / drive / park / approach / alight
    zone: str | None
    zone_source: (
        str | None
    )  # "text" (named in the frame text) | "telemetry" (display/search only) | None
    evidence_text: str
    extraction_mode: ExtractionMode
    uncertainty: str | None = None
    track_id: str | None = None


class Track(Strict):
    """One continuous episode of an associated object (closes on observed exit or > 45 s gap)."""

    track_id: str
    mission_id: str
    object_class: ObjectClass
    category: str
    attributes: dict[str, str]
    zone: str | None
    first_seen: datetime
    last_seen: datetime  # last positive presence observation (exit reports excluded, D-014)
    state: TrackState
    ambiguous: bool
    entry_frame_id: str | None  # set only when an entry was explicitly observed
    exit_frame_id: str | None
    closed_reason: str | None  # "exit" | "gap"
    ended_at: datetime | None


class Event(Strict):
    event_id: str
    mission_id: str
    kind: EventKind
    track_id: str | None
    object_class: ObjectClass | None
    category: str | None
    attributes: dict[str, str]
    zone: str | None
    started_at: datetime
    ended_at: datetime | None
    last_seen: datetime
    status: str  # open | closed
    provenance: str  # "observed" (entry/exit stated in text) | "inferred" (presence episode)
    frame_id: str | None  # observed entry/exit frame; first frame for a presence episode
    observed_span_s: float


class AlertStatus(StrEnum):
    open = "open"
    resolved = "resolved"


class Evidence(Strict):
    kind: str  # frame | telemetry | event
    ref: str
    at: datetime | None
    summary: str


class Alert(Strict):
    alert_id: str
    mission_id: str
    rule_id: str
    policy_version: str
    severity: Severity
    incident_key: str
    zone: str | None  # zone-level location; None = unknown
    event_time: datetime  # event time of the confirming observation / sample
    processed_at: datetime  # wall clock when the confirming step committed
    status: AlertStatus
    rationale: str
    recommendation: str
    evidence: list[Evidence]
    dispatch_status: DispatchStatus


# ---- scenario files (data/scenarios/**; runtime inputs only, never labels) ----------------------


class ScenarioFrameSpec(Strict):
    at: AwareDatetime
    text: str = Field(max_length=2000)
    # delivery anomalies (dev scenarios): duplicate copy, conflicting copy, delivered late
    duplicate: bool = False
    conflict_text: str | None = None
    late_by_s: int | None = Field(default=None, gt=0)
    # telemetry anomalies at this frame's sample
    telemetry: str | None = Field(default=None, pattern=r"^(stale|invalid)$")
    invalid: str | None = Field(default=None, pattern=r"^naive_timestamp$")


class ScenarioSpec(Strict):
    scenario_id: str = Field(pattern=r"^[A-Z][0-9]{1,2}$")
    title: str
    split: str = Field(pattern=r"^(dev|heldout)$")
    property_id: str
    property_version: int
    timezone: str
    seed: int
    cadence_s: int = Field(gt=0, le=300)
    start: AwareDatetime
    end: AwareDatetime
    patrol_windows: list[tuple[AwareDatetime, AwareDatetime]]
    battery: list[tuple[AwareDatetime, float]] = Field(min_length=1)
    telemetry_missing: list[tuple[AwareDatetime, AwareDatetime]] = []
    filler: list[str] = Field(min_length=1)
    frames: list[ScenarioFrameSpec]
