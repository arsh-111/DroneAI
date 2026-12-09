import json
from datetime import UTC, datetime, timedelta

import pytest

from sentinel.config import ROOT
from sentinel.ingestion import (
    MAX_BATCH_FRAMES,
    create_mission,
    ingest_frame,
    ingest_telemetry,
    step,
)
from sentinel.schemas import FrameStatus

EXP = json.loads((ROOT / "data" / "evaluation" / "dev_expectations.json").read_text("utf-8"))


def _mission(repo, sid="D4", split="dev"):
    return create_mission(repo, sid, split).mission_id


def _replay_all(repo, mid, split="dev"):
    while not step(repo, mid, MAX_BATCH_FRAMES, split).done:
        pass


def _tel(t, **kw):
    return {
        "observed_at": t,
        "lat": -30.0,
        "lon": -20.0,
        "altitude_m": 35.0,
        "battery_percent": 80.0,
        "zone": "driveway",
        "drone_state": "patrolling",
        **kw,
    }


def test_naive_timestamp_frame_is_rejected_with_reason(repo):
    mid = _mission(repo)
    assert (
        ingest_frame(
            repo,
            mid,
            {"frame_id": "x1", "captured_at": "2026-12-07T10:00:00", "raw_description": "a"},
        )
        == "rejected"
    )
    (row,) = repo.rejects(mid)
    assert row["kind"] == "frame" and "captured_at" in row["reason"]


@pytest.mark.parametrize("skew,linked", [(10, True), (11, False)])
def test_telemetry_skew_boundary(repo, skew, linked):
    mid = _mission(repo)
    frame_at = datetime(2026, 12, 7, 4, 31, 0, tzinfo=UTC)  # 10:01:00 +05:30
    ingest_telemetry(repo, mid, _tel((frame_at - timedelta(seconds=skew)).isoformat()))
    ingest_frame(
        repo, mid, {"frame_id": "f", "captured_at": frame_at.isoformat(), "raw_description": "x"}
    )
    f = repo.get_frame(mid, "f")
    assert (f.telemetry is not None) is linked
    if linked:
        assert f.telemetry.battery_percent == 80.0


def test_missing_telemetry_is_unknown_not_zero(repo):
    mid = _mission(repo)
    ingest_frame(
        repo,
        mid,
        {"frame_id": "f", "captured_at": "2026-12-07T10:01:00+05:30", "raw_description": ""},
    )
    f = repo.get_frame(mid, "f")
    assert f.status == FrameStatus.accepted and f.telemetry is None and f.raw_description == ""


def test_invalid_telemetry_rejected_and_partial_missing_stays_null(repo):
    mid = _mission(repo)
    assert (
        ingest_telemetry(repo, mid, _tel("2026-12-07T10:00:00+05:30", battery_percent=140))
        == "rejected"
    )
    assert ingest_telemetry(repo, mid, _tel("2026-12-07T10:00:30+05:30", zone="mars")) == "rejected"
    assert (
        ingest_telemetry(repo, mid, _tel("2026-12-07T10:01:00+05:30", battery_percent=None))
        == "accepted"
    )
    assert repo.telemetry_until(mid, None, 10)[0].battery_percent is None


def test_duplicate_and_conflict_handling(repo):
    mid = _mission(repo)
    fr = {
        "frame_id": "f",
        "captured_at": "2026-12-07T10:01:00+05:30",
        "raw_description": "van at gate",
    }
    assert ingest_frame(repo, mid, fr) == "accepted"
    assert ingest_frame(repo, mid, dict(fr)) == "duplicate"
    assert ingest_frame(repo, mid, {**fr, "raw_description": "empty"}) == "rejected"
    assert repo.get_frame(mid, "f").raw_description == "van at gate"
    tel = _tel("2026-12-07T10:00:00+05:30")
    assert ingest_telemetry(repo, mid, tel) == "accepted"
    assert ingest_telemetry(repo, mid, dict(tel)) == "duplicate"
    assert ingest_telemetry(repo, mid, {**tel, "battery_percent": 10}) == "rejected"


def test_d4_replay_matches_dev_expectations(repo):
    mid = _mission(repo, "D4")
    _replay_all(repo, mid)
    exp = EXP["D4"]["ingestion"]
    c = repo.counters(mid)
    assert c.frames_duplicate_ignored == exp["frames_duplicate_ignored"]
    assert c.telemetry_rejected == exp["telemetry_rejected"]
    late, _ = repo.query_frames(mid, status=FrameStatus.late)
    assert [f.frame_id for f in late] == exp["frames_late"]
    rejects = [r for r in repo.rejects(mid) if r["kind"] == "frame"]
    assert [(r["ref"]) for r in rejects] == [e["ref"] for e in exp["frames_rejected"]]
    for r, e in zip(rejects, exp["frames_rejected"], strict=True):
        assert e["reason_contains"] in r["reason"]
    for fid in exp["telemetry_unknown_frames"]:
        assert repo.get_frame(mid, fid).telemetry is None, fid
    assert repo.get_frame(mid, exp["frames_accepted_min_text_empty"]).status == FrameStatus.accepted
    assert c.processed_watermark.isoformat() == "2026-12-07T10:06:00+05:30"
    assert late[0].captured_at < c.processed_watermark  # late frame never moves the watermark


def test_replaying_the_same_inputs_twice_is_idempotent(repo):
    mid = _mission(repo, "D2")
    _replay_all(repo, mid)
    before = repo.counters(mid)
    repo.set_progress(mid, 0)  # force re-delivery of every input without deleting data
    _replay_all(repo, mid)
    after = repo.counters(mid)
    assert (
        after.frames_accepted == before.frames_accepted
        and after.telemetry_accepted == before.telemetry_accepted
    )
    assert after.frames_rejected == before.frames_rejected
    assert (
        after.frames_duplicate_ignored == before.frames_duplicate_ignored + before.frames_accepted
    )


def test_step_counts_frames_and_telemetry_separately_and_bounds_batch(repo):
    mid = _mission(repo, "D1")
    r = step(repo, mid, 3)
    assert r.frames_processed == 3 and r.telemetry_processed >= 3 and r.revision == 1
    with pytest.raises(ValueError):
        step(repo, mid, MAX_BATCH_FRAMES + 1)
    with pytest.raises(ValueError):
        step(repo, mid, 0)


def test_reset_only_affects_its_mission(repo):
    a, b = _mission(repo, "D1"), _mission(repo, "D3")
    step(repo, a, 5)
    step(repo, b, 5)
    repo.begin()
    rev = repo.reset_mission(a)
    repo.commit()
    assert repo.counters(a).frames_accepted == 0 and repo.get_mission(a).cursor == 0 and rev == 2
    assert repo.counters(b).frames_accepted == 5


@pytest.mark.parametrize("sid", ["H1", "H2", "H3", "H4", "H5", "H6", "H7", "H8"])
def test_heldout_scenarios_ingest_cleanly(repo, sid):
    mid = _mission(repo, sid, "heldout")
    _replay_all(repo, mid, "heldout")
    c = repo.counters(mid)
    assert c.frames_rejected == 0 and c.frames_late == 0 and c.telemetry_rejected == 0
    assert (
        c.frames_accepted
        == {"H1": 40, "H2": 42, "H3": 27, "H4": 21, "H5": 21, "H6": 21, "H7": 46, "H8": 93}[sid]
    )
