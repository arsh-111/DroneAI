"""Deterministic rule engine (policy-v1). Thresholds come from `sentinel.config.POLICY`.

Alerts are configured risk signals, not proof of wrongdoing. An LLM never approves, suppresses or
dispatches them. Dedup key = (mission, rule, episode or health incident); the alert ID is a hash
of that key, so retries and re-runs are idempotent.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sentinel.config import POLICY, Policy
from sentinel.repository import Repository
from sentinel.schemas import (
    Alert,
    AlertStatus,
    DispatchStatus,
    Evidence,
    Observation,
    Severity,
    Telemetry,
    Track,
)
from sentinel.spatial import PROPERTY

RESTRICTED_ZONES = frozenset(z.zone_id for z in PROPERTY.zones if z.restricted)


@dataclass(frozen=True)
class Rule:
    rule_id: str
    severity: Severity
    title: str
    recommendation: str


RULES: dict[str, Rule] = {
    r.rule_id: r
    for r in (
        Rule(
            "night_loitering",
            Severity.HIGH,
            "Potential nighttime loitering",
            "Review evidence; verify with authorized personnel.",
        ),
        Rule(
            "restricted_entry",
            Severity.HIGH,
            "Restricted zone entry",
            "Review access authorization and frames.",
        ),
        Rule(
            "repeat_vehicle_visit",
            Severity.INFO,
            "Matching repeat vehicle visits",
            "Review visit history; identity unverified.",
        ),
        Rule(
            "fire_smoke",
            Severity.CRITICAL,
            "Possible fire or smoke",
            "Seek immediate human verification; follow site emergency procedures.",
        ),
        Rule(
            "battery_low",
            Severity.HIGH,
            "Low drone battery",
            "Check drone status; follow approved recovery procedure.",
        ),
        Rule(
            "battery_critical",
            Severity.CRITICAL,
            "Critical drone battery",
            "Prompt operator review; follow approved recovery procedure.",
        ),
        Rule(
            "telemetry_interruption",
            Severity.MEDIUM,
            "Telemetry interruption",
            "Check telemetry link and last known status.",
        ),
    )
}


def alert_id(mission_id: str, rule_id: str, incident_key: str) -> str:
    return (
        "AL-" + hashlib.sha256(f"{mission_id}|{rule_id}|{incident_key}".encode()).hexdigest()[:16]
    )


def raise_alert(
    repo: Repository,
    mission_id: str,
    rule_id: str,
    incident_key: str,
    *,
    zone: str | None,
    event_time: datetime,
    rationale: str,
    evidence: list[Evidence],
    status: AlertStatus = AlertStatus.open,
    policy: Policy = POLICY,
) -> bool:
    rule = RULES[rule_id]
    return repo.insert_alert(
        Alert(
            alert_id=alert_id(mission_id, rule_id, incident_key),
            mission_id=mission_id,
            rule_id=rule_id,
            policy_version=policy.version,
            severity=rule.severity,
            incident_key=incident_key,
            zone=zone,
            event_time=event_time,
            processed_at=datetime.now(UTC),
            status=status,
            rationale=rationale,
            recommendation=rule.recommendation,
            evidence=evidence,
            dispatch_status=DispatchStatus.pending,
        )
    )


def is_night(at: datetime, policy: Policy = POLICY) -> bool:
    h = at.astimezone(ZoneInfo(policy.timezone)).hour
    return h >= policy.night_start_hour or h < policy.night_end_hour


def _zone_ok(rule_id: str, o: Observation, policy: Policy) -> bool:
    """Rules in `text_zone_rules` only accept a zone named in the frame text (D-020)."""
    return rule_id not in policy.text_zone_rules or o.zone_source == "text"


def _frame_ev(o: Observation, note: str = "") -> Evidence:
    return Evidence(
        kind="frame", ref=o.frame_id, at=o.captured_at, summary=(note or o.evidence_text)[:300]
    )


# ---- observation rules ---------------------------------------------------------------------------


def check_loitering(
    repo: Repository, mission_id: str, obs: Observation, track: Track, policy: Policy = POLICY
) -> None:
    """Same person track at the loiter zone (named in the text), observed span >= threshold, night."""
    if (
        obs.object_class != "person"
        or obs.action == "exit"
        or obs.zone != policy.loiter_zone
        or not _zone_ok("night_loitering", obs, policy)
        or not is_night(obs.captured_at, policy)
    ):
        return
    run: list[Observation] = []
    for o in reversed(repo.observations(mission_id, track_id=track.track_id)):
        if o.action == "exit":
            continue  # exit reports are not presence (D-014)
        if (
            o.zone != policy.loiter_zone
            or not _zone_ok("night_loitering", o, policy)
            or not is_night(o.captured_at, policy)
        ):
            break
        run.append(o)
    run.reverse()
    span = (obs.captured_at - run[0].captured_at).total_seconds()
    if span < policy.loiter_min_span_s:
        return
    raise_alert(
        repo,
        mission_id,
        "night_loitering",
        f"track:{track.track_id}",
        zone=policy.loiter_zone,
        event_time=obs.captured_at,
        rationale=(
            f"Same associated person observed at {policy.loiter_zone} for {span:.0f} s"
            f" (threshold {policy.loiter_min_span_s:.0f} s) during restricted hours"
            f" ({policy.night_start_hour:02d}:00-{policy.night_end_hour:02d}:00 local);"
            f" {len(run)} observed frames, track {track.track_id}. Presence is not proof of intent."
        ),
        evidence=[_frame_ev(o) for o in run][-20:],
        policy=policy,
    )


def check_restricted_entry(
    repo: Repository, mission_id: str, obs: Observation, track: Track, policy: Policy = POLICY
) -> None:
    if (
        obs.action != "enter"
        or obs.zone not in RESTRICTED_ZONES
        or not _zone_ok("restricted_entry", obs, policy)
    ):
        return
    raise_alert(
        repo,
        mission_id,
        "restricted_entry",
        f"track:{track.track_id}:{obs.zone}",
        zone=obs.zone,
        event_time=obs.captured_at,
        rationale=f"Explicitly observed {obs.category} entry into restricted zone {obs.zone} (track {track.track_id}).",
        evidence=[
            _frame_ev(o)
            for o in repo.observations(mission_id, track_id=track.track_id)
            if o.captured_at <= obs.captured_at
        ][-5:],
        policy=policy,
    )


def check_fire_smoke(
    repo: Repository, mission_id: str, obs: Observation, track: Track, policy: Policy = POLICY
) -> None:
    if obs.object_class != "fire_smoke":
        return
    raise_alert(
        repo,
        mission_id,
        "fire_smoke",
        f"track:{track.track_id}",
        zone=obs.zone,
        event_time=obs.captured_at,
        rationale=f"Explicit non-negated {obs.category} observation"
        f"{' near ' + obs.zone if obs.zone else ' (zone unknown)'}.",
        evidence=[_frame_ev(obs)],
        policy=policy,
    )


def signature(track: Track, policy: Policy = POLICY) -> dict[str, str]:
    return {k: track.attributes[k] for k in policy.repeat_visit_attributes if k in track.attributes}


def entry_occasions(tracks: list[Track]) -> list[list[Track]]:
    """Group closed entry episodes whose time spans overlap: vehicles entering together are one
    occasion, so they never count as repeat visits of each other (D-015, D-023)."""
    groups: list[list[Track]] = []
    end = None
    for t in sorted(tracks, key=lambda t: (t.first_seen, t.track_id)):
        t_end = t.ended_at or t.last_seen
        if groups and end is not None and t.first_seen <= end:
            groups[-1].append(t)
            end = max(end, t_end)
        else:
            groups.append([t])
            end = t_end
    return groups


def check_repeat_visit(
    repo: Repository, mission_id: str, track: Track, policy: Policy = POLICY
) -> None:
    """Called when a vehicle episode starts with an observed entry.

    Counts sequential, non-overlapping entry occasions with identical stated attributes on the same
    local day (D-015); overlapping episodes form one occasion (D-023). Matching attributes are a possible repeat visit, never a verified identity.
    """
    sig = signature(track, policy)
    if track.object_class != "vehicle" or track.entry_frame_id is None or not sig:
        return
    tz = ZoneInfo(policy.timezone)
    day = track.first_seen.astimezone(tz).date()
    prior = [
        t
        for t in repo.tracks(mission_id)
        if t.track_id != track.track_id
        and t.object_class == "vehicle"
        and t.category == track.category
        and t.entry_frame_id is not None
        and signature(t, policy) == sig
        and t.first_seen.astimezone(tz).date() == day
        and t.state == "closed"
        and (t.ended_at or t.last_seen) < track.first_seen
    ]
    occasions = entry_occasions(prior)
    if len(occasions) + 1 < policy.repeat_visit_min_episodes:
        return
    desc = " ".join(sig[k] for k in policy.repeat_visit_attributes if k in sig)
    together = sum(1 for o in occasions if len(o) > 1)
    note = (
        f" {together} earlier occasion(s) had several matching vehicles entering together;"
        " each such occasion counts once."
        if together
        else ""
    )
    firsts: dict[
        str, Track
    ] = {}  # one evidence item per entry frame (vehicles entering together share one)
    for t in sorted([*prior, track], key=lambda t: (t.first_seen, t.track_id)):
        firsts.setdefault(t.entry_frame_id, t)
    raise_alert(
        repo,
        mission_id,
        "repeat_vehicle_visit",
        f"track:{track.track_id}",
        zone=track.zone,
        event_time=track.first_seen,
        rationale=(
            f"{len(occasions) + 1} sequential, non-overlapping observed entry occasions of a {desc}"
            f" {track.category} on {day.isoformat()} (local).{note}"
            " Matching attributes only: identity unverified."
        ),
        evidence=[
            Evidence(
                kind="frame",
                ref=t.entry_frame_id,
                at=t.first_seen,
                summary=f"Observed entry, episode {t.track_id}",
            )
            for t in firsts.values()
        ],
        policy=policy,
    )


# ---- drone-health rules (telemetry stream, independent of perception) ---------------------------


def check_battery(
    repo: Repository, mission_id: str, sample: Telemetry, policy: Policy = POLICY
) -> None:
    b = sample.battery_percent
    if b is None:
        return
    ev = [
        Evidence(
            kind="telemetry",
            ref=str(sample.sample_id),
            at=sample.observed_at,
            summary=f"battery {b:g}%",
        )
    ]
    inc = repo.open_incident(mission_id, "battery")
    if inc is not None:
        seq = inc["seq"]
        if b > policy.battery_recover_pct:
            repo.update_incident(mission_id, "battery", seq, closed_at=sample.observed_at)
            for rule in ("battery_low", "battery_critical"):
                repo.set_alert_status(
                    alert_id(mission_id, rule, f"incident:{seq}"), AlertStatus.resolved.value
                )
        elif b <= policy.battery_critical_pct and inc["level"] == "low":
            repo.update_incident(mission_id, "battery", seq, level="critical")
            raise_alert(
                repo,
                mission_id,
                "battery_critical",
                f"incident:{seq}",
                zone=None,
                event_time=sample.observed_at,
                rationale=f"Battery {b:g}% <= {policy.battery_critical_pct:g}%; escalation of"
                f" battery incident {seq} (linked low-battery alert).",
                evidence=ev,
                policy=policy,
            )
        return
    if b <= policy.battery_critical_pct:
        seq = repo.open_new_incident(mission_id, "battery", "critical", sample.observed_at)
        raise_alert(
            repo,
            mission_id,
            "battery_critical",
            f"incident:{seq}",
            zone=None,
            event_time=sample.observed_at,
            rationale=f"Battery {b:g}% <= {policy.battery_critical_pct:g}% (battery incident {seq}).",
            evidence=ev,
            policy=policy,
        )
    elif b <= policy.battery_low_pct:
        seq = repo.open_new_incident(mission_id, "battery", "low", sample.observed_at)
        raise_alert(
            repo,
            mission_id,
            "battery_low",
            f"incident:{seq}",
            zone=None,
            event_time=sample.observed_at,
            rationale=f"Battery {b:g}% <= {policy.battery_low_pct:g}% (battery incident {seq});"
            f" closes when battery > {policy.battery_recover_pct:g}%.",
            evidence=ev,
            policy=policy,
        )


def check_telemetry_gap(
    repo: Repository,
    mission_id: str,
    now: datetime,
    *,
    fresh_sample: Telemetry | None,
    frame_id: str | None,
    mission_start: datetime,
    policy: Policy = POLICY,
) -> None:
    """Detected only as event time advances (no independent clock). `fresh_sample` = a sample just
    accepted at `now`; otherwise a frame at `now` is advancing the clock."""
    prev = [
        t
        for t in repo.telemetry_until(mission_id, now, 2)
        if fresh_sample is None or t.sample_id != fresh_sample.sample_id
    ]
    last = prev[-1] if prev else None
    baseline = last.observed_at if last else mission_start
    gap = (now - baseline).total_seconds()
    inc = repo.open_incident(mission_id, "telemetry")
    ev = []
    if last is not None:
        ev.append(
            Evidence(
                kind="telemetry",
                ref=str(last.sample_id),
                at=last.observed_at,
                summary="last valid telemetry sample before the gap",
            )
        )
    if fresh_sample is not None:
        if inc is not None:
            repo.update_incident(mission_id, "telemetry", inc["seq"], closed_at=now)
            repo.set_alert_status(
                alert_id(mission_id, "telemetry_interruption", f"incident:{inc['seq']}"),
                AlertStatus.resolved.value,
            )
        elif gap > policy.telemetry_gap_s:
            # gap only visible on recovery (no frames during it): record it, already resolved
            seq = repo.open_new_incident(mission_id, "telemetry", None, baseline)
            repo.update_incident(mission_id, "telemetry", seq, closed_at=now)
            ev.append(
                Evidence(
                    kind="telemetry",
                    ref=str(fresh_sample.sample_id),
                    at=now,
                    summary="first fresh sample after the gap",
                )
            )
            raise_alert(
                repo,
                mission_id,
                "telemetry_interruption",
                f"incident:{seq}",
                zone=None,
                event_time=now,
                status=AlertStatus.resolved,
                rationale=f"No valid telemetry for {gap:.0f} s (> {policy.telemetry_gap_s:.0f} s);"
                " detected on recovery.",
                evidence=ev,
                policy=policy,
            )
        return
    if inc is None and gap > policy.telemetry_gap_s:
        seq = repo.open_new_incident(mission_id, "telemetry", None, baseline)
        if frame_id:
            ev.append(
                Evidence(
                    kind="frame",
                    ref=frame_id,
                    at=now,
                    summary="frame processed without fresh telemetry",
                )
            )
        raise_alert(
            repo,
            mission_id,
            "telemetry_interruption",
            f"incident:{seq}",
            zone=None,
            event_time=now,
            rationale=f"No valid fresh telemetry for {gap:.0f} s of event time"
            f" (> {policy.telemetry_gap_s:.0f} s); clears on the next fresh sample.",
            evidence=ev,
            policy=policy,
        )
