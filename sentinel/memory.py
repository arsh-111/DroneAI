"""Temporal memory: conservative track association and episodes, persisted in SQLite.

A track is one continuous episode of one associated object within a mission. It starts at the
first positive observation (that is not an entry event by itself), closes on an explicitly
observed exit or when no positive observation arrives within the max gap. Exit reports are not
presence (D-014). Simultaneous similar objects are never merged: a track takes at most one
observation per frame, so "two vans" opens two tracks. Working state lives in the DB, so a
restarted process continues exactly where it stopped.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sentinel.config import POLICY, Policy
from sentinel.repository import Repository
from sentinel.schemas import Event, EventKind, Observation, Track, TrackState


def _compatible(o: Observation, t: Track) -> bool:
    if o.object_class != t.object_class:
        return False
    if o.object_class == "fire_smoke":
        return o.zone is None or t.zone is None or o.zone == t.zone
    if o.category != t.category and "vehicle" not in (o.category, t.category):
        return False
    return all(t.attributes[k] == v for k, v in o.attributes.items() if k in t.attributes)


def expire(repo: Repository, mission_id: str, now: datetime, policy: Policy = POLICY) -> None:
    """Close active episodes whose last positive observation is older than the max gap."""
    limit = timedelta(seconds=policy.max_observation_gap_s)
    for t in repo.tracks(mission_id, TrackState.active.value):
        if now - t.last_seen > limit:
            _close(repo, t, "gap", t.last_seen, None)


def _close(repo: Repository, t: Track, reason: str, at: datetime, exit_frame: str | None) -> Track:
    closed = t.model_copy(
        update={
            "state": TrackState.closed,
            "closed_reason": reason,
            "ended_at": at,
            "exit_frame_id": exit_frame,
        }
    )
    repo.save_track(closed)
    ep = repo.episode_event(t.mission_id, t.track_id)
    if ep is not None:
        repo.save_event(ep.model_copy(update={"status": "closed", "ended_at": at}))
    return closed


def _event(
    repo: Repository,
    mission_id: str,
    kind: EventKind,
    o: Observation,
    track: Track | None,
    provenance: str,
    status: str,
) -> Event:
    return Event(
        event_id=repo.next_id(mission_id, "events", "E"),
        mission_id=mission_id,
        kind=kind,
        track_id=track.track_id if track else None,
        object_class=o.object_class,
        category=o.category,
        attributes=track.attributes if track else o.attributes,
        zone=o.zone,
        started_at=o.captured_at,
        ended_at=o.captured_at if status == "closed" else None,
        last_seen=o.captured_at,
        status=status,
        provenance=provenance,
        frame_id=o.frame_id,
        observed_span_s=0.0,
    )


def associate(
    repo: Repository, mission_id: str, observations: list[Observation], policy: Policy = POLICY
) -> list[tuple[Observation, Track | None, bool]]:
    """Assign one frame's observations to episodes. Returns (observation, track, is_new_track)."""
    active = repo.tracks(mission_id, TrackState.active.value)
    claimed: set[str] = set()
    out: list[tuple[Observation, Track | None, bool]] = []
    for o in observations:
        multi = (
            o.object_class == "fire_smoke"
        )  # smoke and flames in one frame are one hazard episode
        cands = [t for t in active if _compatible(o, t) and (multi or t.track_id not in claimed)]
        cands.sort(key=lambda t: (t.last_seen, t.track_id), reverse=True)
        note = f"ambiguous association: {len(cands)} candidate episodes" if len(cands) > 1 else None
        if note:
            o = o.model_copy(
                update={"uncertainty": "; ".join(x for x in (o.uncertainty, note) if x)}
            )
            for c in cands:
                if not c.ambiguous:
                    c2 = c.model_copy(update={"ambiguous": True})
                    repo.save_track(c2)
                    active[active.index(c)] = c2
            cands = [t for t in active if t.track_id in {c.track_id for c in cands}]
            cands.sort(key=lambda t: (t.last_seen, t.track_id), reverse=True)

        if o.action == "exit":
            if cands:
                t = cands[0]
                claimed.add(t.track_id)
                active.remove(t)
                closed = _close(repo, t, "exit", o.captured_at, o.frame_id)
                repo.save_event(
                    _event(repo, mission_id, EventKind.exit, o, closed, "observed", "closed")
                )
                o = o.model_copy(update={"track_id": t.track_id})
                out.append((o, closed, False))
            else:
                repo.save_event(
                    _event(repo, mission_id, EventKind.exit, o, None, "observed", "closed")
                )
                out.append((o, None, False))
            if o.track_id:
                repo.set_observation_track(mission_id, o.observation_id, o.track_id)
            continue

        if cands:
            t = cands[0]
            attrs = {**t.attributes, **o.attributes}
            t = t.model_copy(
                update={"last_seen": o.captured_at, "zone": o.zone or t.zone, "attributes": attrs}
            )
            repo.save_track(t)
            active[[a.track_id for a in active].index(t.track_id)] = t
            ep = repo.episode_event(mission_id, t.track_id)
            if ep is not None:
                repo.save_event(
                    ep.model_copy(
                        update={
                            "last_seen": o.captured_at,
                            "observed_span_s": (o.captured_at - t.first_seen).total_seconds(),
                            "attributes": attrs,
                            "zone": t.zone,
                        }
                    )
                )
            if o.action == "enter":
                repo.save_event(
                    _event(repo, mission_id, EventKind.entry, o, t, "observed", "closed")
                )
            is_new = False
        else:
            t = Track(
                track_id=repo.next_id(mission_id, "tracks", "T"),
                mission_id=mission_id,
                object_class=o.object_class,
                category=o.category,
                attributes=dict(o.attributes),
                zone=o.zone,
                first_seen=o.captured_at,
                last_seen=o.captured_at,
                state=TrackState.active,
                ambiguous=False,
                entry_frame_id=o.frame_id if o.action == "enter" else None,
                exit_frame_id=None,
                closed_reason=None,
                ended_at=None,
            )
            repo.save_track(t)
            active.append(t)
            kind = EventKind.visit if o.action == "enter" else EventKind.presence
            repo.save_event(_event(repo, mission_id, kind, o, t, "inferred", "open"))
            if o.action == "enter":
                repo.save_event(
                    _event(repo, mission_id, EventKind.entry, o, t, "observed", "closed")
                )
            is_new = True
        claimed.add(t.track_id)
        o = o.model_copy(update={"track_id": t.track_id})
        repo.set_observation_track(mission_id, o.observation_id, t.track_id)
        out.append((o, t, is_new))
    return out
