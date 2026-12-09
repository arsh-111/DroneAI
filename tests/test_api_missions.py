import pytest
from fastapi.testclient import TestClient

from sentinel.api.main import create_app


@pytest.fixture
def app(tmp_path):
    return create_app(static_dir=tmp_path, data_dir=tmp_path / "data")


@pytest.fixture
def client(app):
    return TestClient(app)


def _mission(c, sid="D3"):
    r = c.post("/api/v1/missions", json={"scenario_id": sid})
    assert r.status_code == 201
    return r.json()["mission"]["mission_id"], r.json()["mission"]["revision"]


def _step(c, mid, rev, rid, frames=20, **kw):
    return c.post(
        f"/api/v1/missions/{mid}/replay/step",
        json={"request_id": rid, "expected_revision": rev, "frames": frames},
        **kw,
    )


def test_create_mission_snapshot_counts_frames_and_telemetry_separately(client):
    r = client.post("/api/v1/missions", json={"scenario_id": "D2"})
    snap = r.json()
    assert snap["mission"]["policy_version"] == "policy-v1"
    assert snap["frames_total"] == 53 and snap["deliveries_total"] == 53 + 503
    assert snap["counters"]["frames_accepted"] == 0 and snap["latest_telemetry"] is None
    assert (
        client.post("/api/v1/missions", json={"scenario_id": "H1"}).status_code == 404
    )  # held-out never exposed
    assert client.post("/api/v1/missions", json={"scenario_id": "../x"}).status_code == 422


def test_step_alert_evidence_frames_and_image(client):
    mid, rev = _mission(client)
    r = _step(client, mid, rev, "req-0001")
    assert r.status_code == 200
    body = r.json()
    assert body["step"]["frames_processed"] == 20 and body["snapshot"]["alerts_total"] == 1
    (alert,) = client.get(f"/api/v1/missions/{mid}/alerts").json()["items"]
    assert alert["rule_id"] == "night_loitering" and alert["severity"] == "HIGH"
    detail = client.get(f"/api/v1/missions/{mid}/alerts/{alert['alert_id']}").json()
    assert detail["dispatches"] == [{"status": "delivered", "error": None}]
    refs = [e["ref"] for e in detail["alert"]["evidence"]]
    assert refs[-1] == "D3-1207-000240"
    fd = client.get(f"/api/v1/missions/{mid}/frames/{refs[0]}").json()
    assert fd["observations"][0]["category"] == "person" and fd["image_label"].startswith(
        "SIMULATED"
    )
    img = client.get(fd["image_url"])
    assert (
        img.status_code == 200
        and img.headers["content-type"] == "image/png"
        and img.content[:4] == b"\x89PNG"
    )
    assert (
        client.get(fd["image_url"], headers={"If-None-Match": img.headers["etag"]}).status_code
        == 304
    )
    persons = client.get(f"/api/v1/missions/{mid}/frames", params={"object_type": "person"}).json()
    assert persons["total"] == 5
    ev = client.get(f"/api/v1/missions/{mid}/events", params={"object_type": "person"}).json()
    assert ev["items"][0]["kind"] == "presence"


def test_image_route_only_serves_ingested_frames(client):
    mid, rev = _mission(client)
    _step(client, mid, rev, "req-0001", frames=1)
    assert client.get(f"/api/v1/missions/{mid}/frames/D3-1207-000600/image").status_code == 404
    assert client.get(f"/api/v1/missions/{mid}/frames/..%2F..%2Fx/image").status_code == 404


def test_stale_revision_409_with_snapshot_and_request_id_idempotency(client):
    mid, rev = _mission(client)
    first = _step(client, mid, rev, "req-0001", frames=2).json()
    again = _step(client, mid, rev, "req-0001", frames=2)
    assert again.status_code == 200 and again.json() == first  # same answer, no second step
    stale = _step(client, mid, rev, "req-0002", frames=2)
    assert stale.status_code == 409
    body = stale.json()
    assert body["error"]["code"] == "stale_revision"
    assert body["snapshot"]["mission"]["revision"] == first["snapshot"]["mission"]["revision"]
    assert body["snapshot"]["counters"]["frames_accepted"] == 2


def test_reset_clears_derived_state_and_bumps_revision(client):
    mid, rev = _mission(client)
    s = _step(client, mid, rev, "req-0001").json()["snapshot"]
    r = client.post(
        f"/api/v1/missions/{mid}/replay/reset",
        json={"request_id": "req-0002", "expected_revision": s["mission"]["revision"]},
    )
    snap = r.json()["snapshot"]
    assert snap["mission"]["revision"] > s["mission"]["revision"]
    assert (snap["alerts_total"], snap["events_total"], snap["counters"]["frames_accepted"]) == (
        0,
        0,
        0,
    )
    assert (
        _step(client, mid, s["mission"]["revision"], "req-0003").status_code == 409
    )  # stale step after reset


def test_ownership_is_enforced_on_every_mission_route(app):
    a, b = TestClient(app), TestClient(app)
    mid, rev = _mission(a)
    _step(a, mid, rev, "req-0001")
    aid = a.get(f"/api/v1/missions/{mid}/alerts").json()["items"][0]["alert_id"]
    b.get("/api/v1/scenarios")  # b has its own session
    for path in (
        f"/api/v1/missions/{mid}",
        f"/api/v1/missions/{mid}/spatial",
        f"/api/v1/missions/{mid}/frames",
        f"/api/v1/missions/{mid}/frames/D3-1207-000100",
        f"/api/v1/missions/{mid}/frames/D3-1207-000100/image",
        f"/api/v1/missions/{mid}/events",
        f"/api/v1/missions/{mid}/alerts",
        f"/api/v1/missions/{mid}/alerts/{aid}",
    ):
        r = b.get(path)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found", path
    assert _step(b, mid, 1, "req-0009").status_code == 404
    reset = b.post(
        f"/api/v1/missions/{mid}/replay/reset",
        json={"request_id": "req-0010", "expected_revision": 1},
    )
    assert reset.status_code == 404
    assert a.get(f"/api/v1/missions/{mid}").json()["alerts_total"] == 1  # untouched


def test_origin_check_on_mutations(client):
    bad = client.post(
        "/api/v1/missions", json={"scenario_id": "D1"}, headers={"Origin": "https://evil.example"}
    )
    assert bad.status_code == 403 and bad.json()["error"]["code"] == "forbidden"
    ok = client.post(
        "/api/v1/missions", json={"scenario_id": "D1"}, headers={"Origin": "http://testserver"}
    )
    assert ok.status_code == 201
    dev = client.post(
        "/api/v1/missions", json={"scenario_id": "D1"}, headers={"Origin": "http://localhost:5173"}
    )
    assert dev.status_code == 201


def test_bounds_and_validation(client):
    mid, rev = _mission(client)
    assert _step(client, mid, rev, "req-0001", frames=21).status_code == 422
    assert _step(client, mid, rev, "short", frames=1).status_code == 422
    assert client.get(f"/api/v1/missions/{mid}/frames", params={"limit": 101}).status_code == 422
    assert (
        client.get(f"/api/v1/missions/{mid}/frames", params={"keyword": "x" * 101}).status_code
        == 422
    )
    assert (
        client.get(f"/api/v1/missions/{mid}/frames", params={"zone": "DROP TABLE"}).status_code
        == 422
    )


def test_spatial_inspection_time_never_leaks_future_alerts(client):
    mid, rev = _mission(client)
    _step(client, mid, rev, "req-0001")
    full = client.get(f"/api/v1/missions/{mid}/spatial").json()
    assert full["scene"]["synthetic"] is True
    (ref,) = full["snapshot"]["incident_refs"]
    assert ref["zone"] == "main_gate" and ref["location"] == "Approximate zone location"
    early = client.get(
        f"/api/v1/missions/{mid}/spatial", params={"at": "2026-12-07T00:02:00+05:30"}
    ).json()
    assert early["snapshot"]["incident_refs"] == []
    assert all(t["observed_at"] <= "2026-12-07T00:02:00+05:30" for t in early["snapshot"]["trail"])
    future = client.get(
        f"/api/v1/missions/{mid}/spatial", params={"at": "2030-01-01T00:00:00+00:00"}
    ).json()
    assert future["snapshot"]["inspection_time"] == full["snapshot"]["processed_watermark"]


def test_overlapping_replay_is_refused(app, client):
    mid, rev = _mission(client)
    sid = client.cookies["sid"]
    lock = app.state.mission_locks.setdefault(f"replay:{sid}:{mid}", __import__("threading").Lock())
    lock.acquire()
    try:
        r = _step(client, mid, rev, "req-0001")
        assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"
    finally:
        lock.release()
    assert _step(client, mid, rev, "req-0001").status_code == 200
