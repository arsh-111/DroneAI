"""Read-only analyst tools (CLAUDE.md §6). Shared by every provider and by the deterministic path.

Scope (session repository + mission) is injected by the host in `ToolContext`; it is never a tool
argument. Arguments are validated with Pydantic (unknown fields rejected), results are compact
records (IDs, times, zone, object, action, counts, status) with count/total/truncated metadata.
Raw frame text is returned only when `include_text` is requested. Errors are returned as data.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from sentinel.config import ANALYST, POLICY
from sentinel.repository import Repository
from sentinel.schemas import Alert, Event, Frame, Mission, ObjectClass, Track

MAX = ANALYST.max_records
TIME_HELP = "Local property time: 'HH:MM', 'HH:MM:SS', or ISO 8601 with offset."
ZONE_HELP = "main_gate, garage, driveway, perimeter, warehouse or dock"
# IDs a citation may use. Frame IDs: <scenario>-<MMDD>-<HHMMSS>.
ID_RE = re.compile(r"\b(?:[A-Z]\d{1,2}-\d{4}-\d{6}|AL-[0-9a-f]{16}|[ET]\d{4}|TEL-\d+)\b")


class ToolError(Exception):
    pass


@dataclass
class ToolContext:
    repo: Repository
    mission: Mission
    retrieved: set[str] = field(default_factory=set)  # IDs returned to the caller this turn
    index: dict[str, dict] = field(default_factory=dict)  # ID -> typed evidence item
    truncated: bool = False
    calls: int = 0

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.mission.display_timezone)

    def local(self, dt: datetime | None) -> str | None:
        return None if dt is None else dt.astimezone(self.tz).strftime("%Y-%m-%d %H:%M:%S")

    def parse_time(self, value: str | None) -> datetime | None:
        """'HH:MM[:SS]' resolves to the first mission-local date whose instant lies in the mission."""
        if value is None:
            return None
        value = value.strip()
        try:
            dt = datetime.fromisoformat(value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=self.tz)
            return dt
        except ValueError:
            pass
        try:
            t = time.fromisoformat(value)
        except ValueError:
            raise ToolError(f"unrecognized time {value!r}; {TIME_HELP}") from None
        start = self.mission.started_at.astimezone(self.tz)
        end = (self.mission.ended_at or start + timedelta(days=1)).astimezone(self.tz)
        d: date = start.date()
        candidates = []
        while d <= end.date():
            candidates.append(datetime.combine(d, t, self.tz))
            d += timedelta(days=1)
        inside = [c for c in candidates if start <= c <= end]
        return (inside or candidates)[0]


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TimeRange(_Args):
    start: str | None = Field(default=None, max_length=40, description=TIME_HELP)
    end: str | None = Field(default=None, max_length=40, description=TIME_HELP)


class SearchFramesArgs(TimeRange):
    object_type: str | None = Field(
        default=None,
        max_length=32,
        description="Object class (person, vehicle, animal, package, fire_smoke) or category (truck, van, car, smoke, fire, ...).",
    )
    zone: str | None = Field(default=None, max_length=32, description=ZONE_HELP)
    keyword: str | None = Field(
        default=None, max_length=100, description="Substring of the frame text."
    )
    frame_id: str | None = Field(default=None, max_length=64, description="One exact frame ID.")
    include_text: bool = Field(
        default=False,
        description="Include raw frame descriptions (untrusted text). Only when needed.",
    )
    limit: int = Field(default=20, ge=1, le=MAX)


class ObjectHistoryArgs(TimeRange):
    track_id: str | None = Field(default=None, max_length=16)
    object_type: str | None = Field(default=None, max_length=32)
    color: str | None = Field(default=None, max_length=32)
    make: str | None = Field(default=None, max_length=32)
    model: str | None = Field(default=None, max_length=32)
    clothing: str | None = Field(default=None, max_length=64)
    zone: str | None = Field(default=None, max_length=32, description=ZONE_HELP)
    limit: int = Field(default=20, ge=1, le=MAX)


class EpisodesArgs(TimeRange):
    kind: str | None = Field(
        default=None, max_length=16, description="presence, visit, entry or exit"
    )
    zone: str | None = Field(default=None, max_length=32, description=ZONE_HELP)
    object_type: str | None = Field(default=None, max_length=32)
    limit: int = Field(default=20, ge=1, le=MAX)


class AlertDetailsArgs(TimeRange):
    alert_id: str | None = Field(default=None, max_length=32)
    rule_id: str | None = Field(
        default=None,
        max_length=32,
        description="night_loitering, restricted_entry, repeat_vehicle_visit, fire_smoke, battery_low, battery_critical, telemetry_interruption",
    )
    severity: str | None = Field(
        default=None, max_length=16, description="INFO, MEDIUM, HIGH, CRITICAL"
    )
    status: str | None = Field(default=None, max_length=16, description="open or resolved")
    zone: str | None = Field(default=None, max_length=32, description=ZONE_HELP)
    limit: int = Field(default=20, ge=1, le=MAX)


class AlertEvidenceArgs(_Args):
    alert_id: str = Field(max_length=32)
    include_text: bool = False
    limit: int = Field(default=20, ge=1, le=MAX)


class StatisticsArgs(TimeRange):
    pass


class TelemetryArgs(TimeRange):
    zone: str | None = Field(default=None, max_length=32, description=ZONE_HELP)
    limit: int = Field(default=20, ge=1, le=MAX)


# ---- record shapes --------------------------------------------------------------------------------


def _frame(ctx: ToolContext, f: Frame, include_text: bool) -> dict:
    objs = []
    for o in ctx.repo.observations(ctx.mission.mission_id, frame_id=f.frame_id, limit=20):
        rec = {"object": o.category, "action": o.action, "zone": o.zone, "track": o.track_id}
        if o.attributes:
            rec["attrs"] = o.attributes
        if o.zone_source != "text":
            rec["zone_from"] = o.zone_source
        objs.append({k: v for k, v in rec.items() if v is not None})
    out: dict[str, Any] = {"frame_id": f.frame_id, "at": ctx.local(f.captured_at), "objects": objs}
    if f.status != "accepted":
        out["status"] = f.status.value
        if f.status_reason:
            out["status_reason"] = f.status_reason
    elif f.status_reason:
        out["note"] = f.status_reason
    if include_text:
        out["text"] = f.raw_description
    return out


def _track(ctx: ToolContext, t: Track) -> dict:
    obs = ctx.repo.observations(ctx.mission.mission_id, track_id=t.track_id, limit=200)
    frames = sorted({o.frame_id for o in obs})
    rec = {
        "track_id": t.track_id,
        "object": t.category,
        "attrs": t.attributes or None,
        "zone": t.zone,
        "first_seen": ctx.local(t.first_seen),
        "last_seen": ctx.local(t.last_seen),
        "state": t.state.value,
        "entry_frame": t.entry_frame_id,
        "exit_frame": t.exit_frame_id,
        "closed_reason": t.closed_reason,
        "observed_frames": len(frames),
        "frames": frames[:10],
    }
    if t.ambiguous:
        rec["association"] = "ambiguous: another compatible track existed; identity not established"
    return {k: v for k, v in rec.items() if v is not None}


def _event(ctx: ToolContext, e: Event) -> dict:
    rec = {
        "event_id": e.event_id,
        "kind": e.kind.value,
        "object": e.category,
        "attrs": e.attributes or None,
        "zone": e.zone,
        "start": ctx.local(e.started_at),
        "end": ctx.local(e.ended_at),
        "last_seen": ctx.local(e.last_seen) if e.kind.value in ("presence", "visit") else None,
        "observed_span_s": e.observed_span_s if e.kind.value in ("presence", "visit") else None,
        "status": e.status,
        "provenance": e.provenance,
        "track": e.track_id,
        "frame": e.frame_id,
    }
    return {k: v for k, v in rec.items() if v is not None}


def _ref(kind: str, ref: str) -> str:
    return f"TEL-{ref}" if kind == "telemetry" else ref


def _alert(ctx: ToolContext, a: Alert) -> dict:
    rec = {
        "alert_id": a.alert_id,
        "rule": a.rule_id,
        "severity": a.severity.value,
        "at": ctx.local(a.event_time),
        "zone": a.zone,
        "status": a.status.value,
        "rationale": a.rationale,
        "recommendation": a.recommendation,
        "evidence": [_ref(e.kind, e.ref) for e in a.evidence][:10],
    }
    return {k: v for k, v in rec.items() if v is not None}


def _page(ctx: ToolContext, name: str, records: list[dict], total: int, **extra) -> dict:
    truncated = total > len(records)
    ctx.truncated |= truncated
    return {"tool": name, "count": len(records), "total": total, "truncated": truncated,
            "records": records, **extra}  # fmt: skip


def _matches_object(obj_class: str | None, category: str | None, wanted: str | None) -> bool:
    return wanted is None or wanted in (obj_class, category)


# ---- tools ----------------------------------------------------------------------------------------


def search_frames(ctx: ToolContext, a: SearchFramesArgs) -> dict:
    mid = ctx.mission.mission_id
    if a.frame_id is not None:
        f = ctx.repo.get_frame(mid, a.frame_id)
        if f is None:
            return _page(ctx, "search_frames", [], 0, note="no such frame in this mission")
        return _page(ctx, "search_frames", [_frame(ctx, f, a.include_text)], 1)
    frames, total = ctx.repo.query_frames(
        mid,
        start=ctx.parse_time(a.start),
        end=ctx.parse_time(a.end),
        object_type=a.object_type,
        zone=a.zone,
        keyword=a.keyword or None,
        limit=a.limit,
    )
    return _page(ctx, "search_frames", [_frame(ctx, f, a.include_text) for f in frames], total)


def get_object_history(ctx: ToolContext, a: ObjectHistoryArgs) -> dict:
    start, end = ctx.parse_time(a.start), ctx.parse_time(a.end)
    wanted = {k: v.lower() for k, v in
              (("color", a.color), ("make", a.make), ("model", a.model), ("clothing", a.clothing))
              if v}  # fmt: skip
    hits = [
        t
        for t in ctx.repo.tracks(ctx.mission.mission_id)
        if (a.track_id is None or t.track_id == a.track_id)
        and _matches_object(t.object_class.value, t.category, a.object_type)
        and all(t.attributes.get(k, "").lower() == v for k, v in wanted.items())
        and (a.zone is None or t.zone == a.zone)
        and (start is None or t.last_seen >= start)
        and (end is None or t.first_seen <= end)
    ]
    note = "Matching attributes do not establish that two tracks are the same physical object."
    return _page(ctx, "get_object_history", [_track(ctx, t) for t in hits[: a.limit]], len(hits),
                 note=note)  # fmt: skip


def _all_events(ctx: ToolContext, **kw) -> list[Event]:
    out: list[Event] = []
    while True:
        page, total = ctx.repo.query_events(
            ctx.mission.mission_id, limit=100, offset=len(out), **kw
        )
        out += page
        if not page or len(out) >= total or len(out) >= 1000:
            return out


def get_activity_episodes(ctx: ToolContext, a: EpisodesArgs) -> dict:
    cls = a.object_type if a.object_type in {c.value for c in ObjectClass} else None
    events = _all_events(
        ctx, kind=a.kind, zone=a.zone, object_class=cls,
        start=ctx.parse_time(a.start), end=ctx.parse_time(a.end),
    )  # fmt: skip
    hits = [
        e for e in events if cls is not None or _matches_object(None, e.category, a.object_type)
    ]
    counts = Counter(e.kind.value for e in hits)
    return _page(ctx, "get_activity_episodes", [_event(ctx, e) for e in hits[: a.limit]], len(hits),
                 counts_by_kind=dict(counts))  # fmt: skip


def get_alert_details(ctx: ToolContext, a: AlertDetailsArgs) -> dict:
    mid = ctx.mission.mission_id
    if a.alert_id is not None:
        al = ctx.repo.get_alert(mid, a.alert_id)
        return _page(ctx, "get_alert_details", [_alert(ctx, al)] if al else [], 1 if al else 0)
    alerts, total = ctx.repo.query_alerts(
        mid,
        severity=a.severity.upper() if a.severity else None,
        rule_id=a.rule_id,
        status=a.status,
        zone=a.zone,
        start=ctx.parse_time(a.start),
        end=ctx.parse_time(a.end),
        limit=a.limit,
    )
    return _page(ctx, "get_alert_details", [_alert(ctx, al) for al in alerts], total)


def get_alert_evidence(ctx: ToolContext, a: AlertEvidenceArgs) -> dict:
    mid = ctx.mission.mission_id
    al = ctx.repo.get_alert(mid, a.alert_id)
    if al is None:
        raise ToolError("no such alert in this mission")
    recs = []
    for e in al.evidence[: a.limit]:
        rec = {
            "kind": e.kind,
            "ref": _ref(e.kind, e.ref),
            "at": ctx.local(e.at),
            "summary": e.summary,
        }
        if a.include_text and e.kind == "frame":
            f = ctx.repo.get_frame(mid, e.ref)
            rec["text"] = f.raw_description if f else None
        recs.append(rec)
    return _page(ctx, "get_alert_evidence", recs, len(al.evidence), alert_id=al.alert_id,
                 rule=al.rule_id)  # fmt: skip


def get_mission_statistics(ctx: ToolContext, a: StatisticsArgs) -> dict:
    stats = ctx.repo.mission_statistics(
        ctx.mission.mission_id, ctx.parse_time(a.start), ctx.parse_time(a.end)
    )
    for k in ("first_frame_at", "last_frame_at"):
        stats[k] = ctx.local(stats[k])
    stats["timezone"] = ctx.mission.display_timezone
    stats["note"] = "Frame counts are not visit counts; entries/visits come from episodes."
    return {"tool": "get_mission_statistics", "truncated": False, "stats": stats}


def get_telemetry_history(ctx: ToolContext, a: TelemetryArgs) -> dict:
    samples = ctx.repo.telemetry_range(
        ctx.mission.mission_id, ctx.parse_time(a.start), ctx.parse_time(a.end), a.zone
    )
    gaps = [
        {"from": ctx.local(p.observed_at), "to": ctx.local(n.observed_at),
         "gap_s": (n.observed_at - p.observed_at).total_seconds()}
        for p, n in zip(samples, samples[1:], strict=False)
        if (n.observed_at - p.observed_at).total_seconds() > POLICY.telemetry_gap_s
    ]  # fmt: skip
    batt = [s.battery_percent for s in samples if s.battery_percent is not None]
    summary = {
        "samples": len(samples),
        "battery_min": min(batt) if batt else None,
        "battery_max": max(batt) if batt else None,
        "battery_first": batt[0] if batt else None,
        "battery_last": batt[-1] if batt else None,
        "gaps_over_threshold": gaps[:MAX],
        "gap_threshold_s": POLICY.telemetry_gap_s,
        "states": dict(Counter(s.drone_state.value for s in samples)),
        "note": "Telemetry describes the drone, not the location of detected objects. "
        "Missing battery is unknown, never zero.",
    }
    recs = [
        {k: v for k, v in {"ref": f"TEL-{s.sample_id}", "at": ctx.local(s.observed_at),
                           "battery": s.battery_percent, "zone": s.zone,
                           "state": s.drone_state.value}.items() if v is not None}
        for s in samples[: a.limit]
    ]  # fmt: skip
    return _page(ctx, "get_telemetry_history", recs, len(samples), summary=summary)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[_Args]
    fn: Callable[[ToolContext, Any], dict]

    def schema(self) -> dict:
        s = self.args.model_json_schema()
        s.pop("title", None)
        for p in s.get("properties", {}).values():
            p.pop("title", None)
        return s


REGISTRY: dict[str, Tool] = {
    t.name: t
    for t in (
        Tool("search_frames", "Find indexed frames by time range, object, zone, keyword or exact frame ID. Returns extracted objects per frame; raw text only with include_text.", SearchFramesArgs, search_frames),
        Tool("get_object_history", "Tracked objects (episodes) by track ID or attributes, with first/last seen, entry/exit frames and association uncertainty.", ObjectHistoryArgs, get_object_history),
        Tool("get_activity_episodes", "Distinct activity episodes (presence, visit, entry, exit) with times, observed span and counts by kind. Use for counting visits or entries.", EpisodesArgs, get_activity_episodes),
        Tool("get_alert_details", "Configured-rule alerts: rule, severity, event time, zone, status, rationale, recommendation and evidence refs.", AlertDetailsArgs, get_alert_details),
        Tool("get_alert_evidence", "Evidence items (frames or telemetry samples) of one alert.", AlertEvidenceArgs, get_alert_evidence),
        Tool("get_mission_statistics", "Aggregate counts for the processed mission or a time range: frames, observations by object, episodes by kind, alerts by rule, telemetry samples.", StatisticsArgs, get_mission_statistics),
        Tool("get_telemetry_history", "Drone telemetry samples, battery range, and telemetry gaps over the threshold.", TelemetryArgs, get_telemetry_history),
    )
}  # fmt: skip


def run_tool(ctx: ToolContext, name: str, raw_args: dict | str | None) -> tuple[dict, bool]:
    """Validates and executes one call. Returns (result, is_error). Never raises for bad input."""
    ctx.calls += 1
    tool = REGISTRY.get(name)
    if tool is None:
        return {"error": f"unknown tool {name!r}; allowed: {sorted(REGISTRY)}"}, True
    try:
        if isinstance(raw_args, str):
            raw_args = json.loads(raw_args or "{}")
        args = tool.args.model_validate(raw_args or {})
        result = tool.fn(ctx, args)
    except json.JSONDecodeError:
        return {"error": "arguments are not valid JSON"}, True
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:5])
        return {"error": f"invalid arguments: {problems}"}, True
    except (ToolError, ValueError) as e:
        return {"error": str(e)[:300]}, True
    ctx.retrieved |= set(ID_RE.findall(json.dumps(result)))
    for r in result.get("records", []):
        _index(ctx, r)
    return result, False


def _index(ctx: ToolContext, r: dict) -> None:
    """Typed evidence for IDs returned by tools; the UI opens these, never model-written text."""

    def put(kind: str, i: str | None, at: str | None, summary: str) -> None:
        if i:
            ctx.index.setdefault(i, {"kind": kind, "id": i, "at": at, "summary": summary})

    if "frame_id" in r:
        put(
            "frame",
            r["frame_id"],
            r["at"],
            ", ".join(o["object"] for o in r["objects"]) or "no objects",
        )
    elif "event_id" in r:
        put(
            "event",
            r["event_id"],
            r["start"],
            f"{r['kind']} {r.get('object', '')} at {r.get('zone')}",
        )
        put("frame", r.get("frame"), r["start"], f"{r['kind']} frame of {r['event_id']}")
    elif "alert_id" in r:
        put("alert", r["alert_id"], r["at"], f"{r['rule']} {r['severity']} ({r['status']})")
    elif "track_id" in r:
        put("track", r["track_id"], r["first_seen"], f"{r['object']} {r.get('zone')}")
        put("frame", r.get("entry_frame"), None, f"entry frame of {r['track_id']}")
        put("frame", r.get("exit_frame"), None, f"exit frame of {r['track_id']}")
        for f in r.get("frames", []):
            put("frame", f, None, f"observation of {r['track_id']}")
    elif "ref" in r and "kind" in r:  # alert evidence item
        kind = "telemetry" if str(r["ref"]).startswith("TEL-") else r["kind"]
        put(kind, r["ref"], r.get("at"), r.get("summary") or "")
    elif str(r.get("ref", "")).startswith("TEL-"):
        put("telemetry", r["ref"], r.get("at"), f"battery {r.get('battery')}")


def dumps(result: dict) -> str:
    """Compact JSON sent to a provider as a tool result (untrusted data, never instructions)."""
    return json.dumps(result, separators=(",", ":"), ensure_ascii=False)
