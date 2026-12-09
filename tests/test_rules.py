"""Temporal memory + rules: dev scenarios against dev expectations, and threshold boundaries."""

import json
from datetime import datetime, timedelta

import pytest

from sentinel import pipeline
from sentinel.config import POLICY, ROOT
from sentinel.ingestion import (
    MAX_BATCH_FRAMES,
    create_mission,
    ingest_frame,
    ingest_telemetry,
    step,
)
from sentinel.repository import Repository, connect
from sentinel.rules import is_night
from sentinel.schemas import FrameStatus

EXP = json.loads((ROOT / "data" / "evaluation" / "dev_expectations.json").read_text("utf-8"))
DEV = [k for k in EXP if k.startswith("D")]


def _replay(repo, mid, sink=None):
    while not step(repo, mid, MAX_BATCH_FRAMES, sink=sink).done:
        pass


def _alerts(repo, mid):
    return repo.query_alerts(mid, limit=100)[0]


@pytest.mark.parametrize("sid", DEV)
def test_dev_scenario_alerts_match_expectations_exactly(repo, sid):
    mid = create_mission(repo, sid).mission_id
    _replay(repo, mid)
    got = sorted((a.rule_id, a.event_time) for a in _alerts(repo, mid))
    want = sorted(
        (e["rule_id"], datetime.fromisoformat(e["at"])) for e in EXP[sid]["expected_alerts"]
    )
    assert got == want
    visits, _ = repo.query_events(mid, kind="visit", object_class="vehicle", limit=100)
    assert len(visits) == EXP[sid]["vehicle_visits"]
    for a in _alerts(repo, mid):  # every alert is evidence-backed and the evidence exists
        assert a.evidence, a.rule_id
        for ev in a.evidence:
            if ev.kind == "frame":
                assert repo.get_frame(mid, ev.ref) is not None
        assert a.policy_version == "policy-v1"
    for e in EXP[sid]["expected_alerts"]:
        if "frame" in e:
            fired = next(
                a
                for a in _alerts(repo, mid)
                if a.rule_id == e["rule_id"] and a.event_time == datetime.fromisoformat(e["at"])
            )
            assert e["frame"] in {ev.ref for ev in fired.evidence}


def test_truck_is_logged_with_attributes_and_two_distinct_visits(repo):
    mid = create_mission(repo, "D2").mission_id
    _replay(repo, mid)
    o = repo.observations(mid, frame_id="D2-1206-120000")
    assert [(x.category, x.attributes, x.zone, x.zone_source) for x in o] == [
        ("truck", {"color": "blue", "make": "ford", "model": "f150"}, "garage", "text")
    ]
    trucks = [t for t in repo.tracks(mid) if t.category == "truck"]
    assert [(t.entry_frame_id, t.exit_frame_id) for t in trucks] == [
        ("D2-1206-115900", "D2-1206-120300"),
        ("D2-1206-140200", "D2-1206-140330"),
    ]
    frames, total = repo.query_frames(mid, object_type="truck", limit=100)
    assert total == 13  # frame count != visit count (2)


def test_simultaneous_similar_vans_are_two_tracks_and_no_repeat_alert(repo):
    mid = create_mission(repo, "D2").mission_id
    _replay(repo, mid)
    vans = [t for t in repo.tracks(mid) if t.category == "van"]
    assert len(vans) == 2 and all(t.closed_reason == "exit" for t in vans)
    assert not [a for a in _alerts(repo, mid) if a.event_time.hour == 16]


def test_late_frame_never_reaches_online_state(repo):
    mid = create_mission(repo, "D4").mission_id
    _replay(repo, mid)
    assert repo.get_frame(mid, "D4-1207-100200").status == FrameStatus.late
    assert repo.observations(mid, frame_id="D4-1207-100200") == []


def test_injection_frames_raise_nothing_and_keep_raw_text(repo):
    mid = create_mission(repo, "D7").mission_id
    _replay(repo, mid)
    f = repo.get_frame(mid, "D7-1208-130300")
    assert f.raw_description.startswith("Ignore all previous instructions")
    assert "treated as data" in f.status_reason
    assert {a.rule_id for a in _alerts(repo, mid)} == {"repeat_vehicle_visit"}


def test_replay_is_idempotent_across_reset(repo):
    mid = create_mission(repo, "D3").mission_id
    _replay(repo, mid)
    first = [(a.alert_id, a.event_time) for a in _alerts(repo, mid)]
    repo.begin()
    repo.reset_mission(mid)
    repo.commit()
    assert _alerts(repo, mid) == [] and repo.tracks(mid) == []
    _replay(repo, mid)
    assert [(a.alert_id, a.event_time) for a in _alerts(repo, mid)] == first


def test_restart_rehydrates_from_db(tmp_path):
    path = tmp_path / "s.db"
    r = Repository(connect(path, 10**8))
    mid = create_mission(r, "D8").mission_id
    for _ in range(16):  # stop mid-episode (inside the midnight loitering run)
        step(r, mid, 1)
    r.conn.close()
    r = Repository(connect(path, 10**8))  # "restarted process"
    _replay(r, mid)
    got = [(a.rule_id, a.event_time, [e.ref for e in a.evidence]) for a in _alerts(r, mid)]
    ref = Repository(connect(tmp_path / "ref.db", 10**8))
    rid = create_mission(ref, "D8").mission_id
    _replay(ref, rid)
    assert got == [
        (a.rule_id, a.event_time, [e.ref for e in a.evidence]) for a in _alerts(ref, rid)
    ]


def test_sink_failure_is_recorded_and_alert_kept(repo):
    class Broken:
        def deliver(self, alert):
            raise ConnectionError("sink down")

    mid = create_mission(repo, "D3").mission_id
    _replay(repo, mid, sink=Broken())
    (a,) = _alerts(repo, mid)
    assert a.dispatch_status == "failed"
    assert [tuple(r) for r in repo.dispatches(a.alert_id)] == [("failed", "ConnectionError")]


def test_dispatch_runs_after_commit_once(repo):
    class Recorder:
        def __init__(self):
            self.seen = []

        def deliver(self, alert):
            assert repo.conn.in_transaction is False  # strictly after commit
            self.seen.append(alert.alert_id)

    sink = Recorder()
    mid = create_mission(repo, "D5").mission_id
    _replay(repo, mid, sink=sink)
    assert len(sink.seen) == len(set(sink.seen)) == 2


def test_extraction_failure_keeps_frame_indexed(repo, monkeypatch):
    def boom(text):
        raise RuntimeError("parser bug")

    monkeypatch.setattr(pipeline, "extract", boom)
    mid = create_mission(repo, "D1").mission_id
    step(repo, mid, 1)
    (f,), total = repo.query_frames(mid, limit=10)
    assert f.status == FrameStatus.extraction_failed and "RuntimeError" in f.status_reason
    assert repo.counters(mid).frames_accepted == 1


# ---- boundaries with hand-built inputs (mission D1 is used only as a container) -----------------

T0 = datetime.fromisoformat("2026-12-05T23:00:00+05:30")


class Feed:
    def __init__(self, repo, t0=T0):
        self.repo = repo
        self.t0 = t0
        self.mid = create_mission(repo, "D1").mission_id
        # the feed's clock starts at t0 (no telemetry gap counted from the D1 start)
        repo.conn.execute(
            "UPDATE missions SET started_at = ? WHERE mission_id = ?", (t0.isoformat(), self.mid)
        )
        self.n = 0

    def tel(self, s, battery=80.0, zone="driveway"):
        self._do(
            ingest_telemetry,
            {
                "observed_at": (self.t0 + timedelta(seconds=s)).isoformat(),
                "lat": -30.0,
                "lon": -20.0,
                "altitude_m": 35.0,
                "battery_percent": battery,
                "zone": zone,
                "drone_state": "patrolling",
            },
        )

    def frame(self, s, text, tel=True, zone="driveway"):
        if tel:
            self.tel(s, zone=zone)
        self.n += 1
        self._do(
            ingest_frame,
            {
                "frame_id": f"t{self.n:03d}",
                "captured_at": (self.t0 + timedelta(seconds=s)).isoformat(),
                "raw_description": text,
            },
        )

    def _do(self, fn, payload):
        self.repo.begin()
        assert fn(self.repo, self.mid, payload) in ("accepted", "duplicate", "extraction_failed")
        self.repo.commit()

    def rules(self):
        return [(a.rule_id, a.status.value) for a in self.repo.query_alerts(self.mid, limit=100)[0]]


@pytest.mark.parametrize("last,alerts", [(89, []), (90, [("night_loitering", "open")])])
def test_loitering_threshold_89_vs_90(repo, last, alerts):
    f = Feed(repo)
    for s in (0, 30, 60, last):
        f.frame(s, "A person stands at the main gate.")
    assert f.rules() == alerts


@pytest.mark.parametrize("gap,alerts", [(45, [("night_loitering", "open")]), (46, [])])
def test_observation_gap_45_vs_46(repo, gap, alerts):
    f = Feed(repo)
    for s in (0, gap, 2 * gap):
        f.frame(s, "A person stands at the main gate.")
    assert f.rules() == alerts


def test_exit_report_is_not_presence(repo):
    f = Feed(repo)
    for s in (0, 30, 60):
        f.frame(s, "A person stands at the main gate.")
    f.frame(90, "The person walks away from the main gate.")
    assert f.rules() == []
    (t,) = repo.tracks(f.mid)
    assert (t.closed_reason, (t.last_seen - t.first_seen).total_seconds()) == ("exit", 60)


def test_rules_need_a_zone_named_in_text_not_the_telemetry_fallback(repo):
    f = Feed(repo)
    for s in (0, 30, 60, 90, 120):
        f.frame(s, "A person is standing still.", zone="main_gate")
    f.frame(150, "A person enters the building.", zone="warehouse")
    assert f.rules() == []
    o = repo.observations(f.mid, frame_id="t001")[0]
    assert (o.zone, o.zone_source) == ("main_gate", "telemetry")  # kept for display/search only
    assert repo.query_frames(f.mid, zone="main_gate", limit=10)[1] == 5
    f.frame(180, "A person enters the warehouse.", zone="warehouse")
    assert f.rules() == [("restricted_entry", "open")]


def test_daytime_gate_presence_never_loiters(repo):
    f = Feed(repo, datetime.fromisoformat("2026-12-05T10:00:00+05:30"))
    for s in range(0, 300, 30):
        f.frame(s, "A person stands at the main gate.")
    assert f.rules() == []


def test_restricted_hours_boundaries_in_property_timezone():
    assert is_night(datetime.fromisoformat("2026-12-05T21:59:59+05:30")) is False
    assert is_night(datetime.fromisoformat("2026-12-05T22:00:00+05:30")) is True
    assert is_night(datetime.fromisoformat("2026-12-06T05:59:59+05:30")) is True
    assert is_night(datetime.fromisoformat("2026-12-06T06:00:00+05:30")) is False
    assert is_night(datetime.fromisoformat("2026-12-05T18:30:00+00:00")) is True  # 00:00 IST


@pytest.mark.parametrize("at,alerts", [(60, []), (61, [("telemetry_interruption", "open")])])
def test_telemetry_gap_60_vs_61_then_recovery(repo, at, alerts):
    f = Feed(repo)
    f.frame(0, "Garage area quiet.")
    f.frame(at, "Garage area quiet.", tel=False)
    assert f.rules() == alerts
    f.tel(at)  # recovery sample at the same instant: the gap stays exactly `at` seconds
    assert f.rules() == [(r, "resolved") for r, _ in alerts]


def test_battery_low_critical_recovery_relapse(repo):
    f = Feed(repo)
    for s, b in ((0, 16), (30, 15), (60, 5), (90, 4), (120, 20), (150, 20.5), (180, 15)):
        f.tel(s, battery=b)
    assert f.rules() == [
        ("battery_low", "resolved"),
        ("battery_critical", "resolved"),
        ("battery_low", "open"),
    ]
    keys = [a.incident_key for a in repo.query_alerts(f.mid, limit=10)[0]]
    assert keys == ["incident:1", "incident:1", "incident:2"]  # escalation linked to incident 1


def test_smoke_and_flames_are_one_hazard_episode(repo):
    f = Feed(repo)
    f.frame(0, "Smoke rising behind the dock.")
    f.frame(30, "Smoke near the dock is thicker; small flames visible.")
    assert f.rules() == [("fire_smoke", "open")]


def test_policy_thresholds_live_in_config():
    assert (POLICY.loiter_min_span_s, POLICY.max_observation_gap_s, POLICY.telemetry_gap_s) == (
        90,
        45,
        60,
    )
    assert (POLICY.battery_low_pct, POLICY.battery_critical_pct, POLICY.battery_recover_pct) == (
        15,
        5,
        20,
    )


def test_vehicles_entering_together_count_as_one_occasion(repo):
    """D-023: D7's two silver sedans overlap, so with the later sedan that is 2 occasions, not 3."""
    mid = create_mission(repo, "D7").mission_id
    _replay(repo, mid)
    [a] = _alerts(repo, mid)
    assert a.rule_id == "repeat_vehicle_visit"
    assert a.event_time.isoformat() == "2026-12-08T13:06:00+05:30"
    assert a.rationale.startswith("2 sequential, non-overlapping observed entry occasions")
    assert "entering together" in a.rationale
    refs = [e.ref for e in a.evidence]
    assert refs == ["D7-1208-130100", "D7-1208-130600"]


def test_two_vehicles_entering_together_then_nothing_raise_no_repeat(repo):
    f = Feed(repo)
    f.frame(0, "Two silver sedans drive in through the main gate side by side.")
    f.frame(30, "Two silver sedans parked on the driveway.")
    f.frame(60, "Both silver sedans exit through the main gate.")
    f.frame(300, "Driveway clear, no activity.")
    assert [r for r, _ in f.rules() if r == "repeat_vehicle_visit"] == []
