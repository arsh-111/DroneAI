import os
import time

import pytest
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException

from sentinel.api.dependencies import (
    CapacityError,
    Session,
    SessionLimits,
    SessionManager,
    require_mission,
)
from sentinel.api.main import create_app
from sentinel.ingestion import create_mission


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(static_dir=tmp_path, data_dir=tmp_path / "data"))


def test_scenarios_lists_dev_only_and_sets_secure_cookie(client):
    r = client.get("/api/v1/scenarios")
    assert r.status_code == 200
    ids = [s["scenario_id"] for s in r.json()["scenarios"]]
    assert ids == ["D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9"]
    d2 = r.json()["scenarios"][1]
    assert d2["frame_count"] > 0 and d2["telemetry_count"] > 0
    cookie = r.headers["set-cookie"].lower()
    assert (
        "sid=" in cookie
        and "httponly" in cookie
        and "samesite=lax" in cookie
        and "path=/" in cookie
    )


def test_session_cookie_is_reused_and_bad_cookie_replaced(client):
    client.get("/api/v1/scenarios")
    sid = client.cookies["sid"]
    client.get("/api/v1/scenarios")
    assert client.cookies["sid"] == sid
    client.cookies.clear()
    r = client.get("/api/v1/scenarios", headers={"Cookie": "sid=../../etc/passwd"})
    assert r.status_code == 200
    assert r.cookies["sid"] not in (sid, "../../etc/passwd")


def test_mission_ownership_is_per_session(tmp_path):
    mgr = SessionManager(tmp_path)
    (a, _), (b, _) = mgr.resolve(None), mgr.resolve(None)
    ra, rb = mgr.repository(a), mgr.repository(b)
    mission = create_mission(ra, "D1")
    assert require_mission(mission.mission_id, Session(a, ra)).mission_id == mission.mission_id
    for mid in (mission.mission_id, "guess", "x" * 500):
        with pytest.raises(HTTPException) as e:
            require_mission(mid, Session(b, rb))
        assert e.value.status_code == 404


def test_capacity_and_idle_expiry(tmp_path):
    mgr = SessionManager(tmp_path, SessionLimits(max_sessions=2, idle_s=60))
    (a, _), (b, _) = mgr.resolve(None), mgr.resolve(None)
    for sid in (a, b):
        mgr.repository(sid).conn.close()
    with pytest.raises(CapacityError):
        mgr.resolve(None)
    mgr._seen[a] -= 120  # a is idle beyond the limit; b stays active
    os.utime(mgr.db_path(a), (time.time() - 120, time.time() - 120))
    c, is_new = mgr.resolve(None)
    assert is_new and not mgr.db_path(a).exists() and mgr.db_path(b).exists()
    assert mgr.resolve(b) == (b, False)
    assert c != a


def test_session_survives_restart(tmp_path):
    sid, _ = SessionManager(tmp_path).resolve(None)
    SessionManager(tmp_path).repository(sid).conn.close()
    assert SessionManager(tmp_path).resolve(sid) == (sid, False)


def test_capacity_returns_503_envelope(tmp_path):
    app = create_app(
        static_dir=tmp_path, data_dir=tmp_path / "d", limits=SessionLimits(max_sessions=0)
    )
    r = TestClient(app).get("/api/v1/scenarios")
    assert r.status_code == 503 and r.json()["error"]["code"] == "unavailable"
