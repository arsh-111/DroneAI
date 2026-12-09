"""Analyst and summary routes: ownership, origin, bounds, locking, caching, reset, no secrets."""

from __future__ import annotations

import logging
import sqlite3
import threading

import pytest
from fastapi.testclient import TestClient

from sentinel.agent import LLMRuntime, SpendLedger
from sentinel.api.main import create_app
from tests.fakes import FakeProvider, calls, final, tool

Q = "/api/v1/missions/{}/analyst/query"


def _app(tmp_path, provider=None):
    rt = (LLMRuntime(provider, None, 1.0, SpendLedger(None)) if provider
          else LLMRuntime(None, "llm_disabled", 0.0, SpendLedger(None)))  # fmt: skip
    return create_app(static_dir=tmp_path, data_dir=tmp_path / "data", llm=rt)


def _replayed(c: TestClient, sid="D3") -> tuple[str, int]:
    r = c.post("/api/v1/missions", json={"scenario_id": sid}).json()
    mid, rev = r["mission"]["mission_id"], r["mission"]["revision"]
    for i in range(100):  # bounded: a stuck replay fails the test instead of hanging
        resp = c.post(f"/api/v1/missions/{mid}/replay/step",
                      json={"request_id": f"req-{i:05d}", "expected_revision": rev, "frames": 20})  # fmt: skip
        assert resp.status_code == 200, resp.text
        snap = resp.json()["snapshot"]
        rev = snap["mission"]["revision"]
        if snap["done"]:
            return mid, rev
    raise AssertionError("replay did not finish")


def _ask(c, mid, q, rid="ask-00001", **kw):
    return c.post(Q.format(mid), json={"question": q, "request_id": rid}, **kw)


def test_deterministic_answer_is_labelled_with_typed_evidence(tmp_path):
    c = TestClient(_app(tmp_path))
    mid, _ = _replayed(c)
    r = _ask(c, mid, "Why was the loitering alert raised?")
    assert r.status_code == 200
    b = r.json()
    assert (b["mode"], b["provider"], b["fallback_reason"]) == (
        "deterministic",
        None,
        "llm_disabled",
    )
    assert "night_loitering" in b["answer"] and b["evidence"][0]["kind"] == "alert"
    assert b["input_tokens"] is None and b["citations_removed"] == []


def test_follow_up_across_requests_and_reset_clears_turns_and_summary(tmp_path):
    c = TestClient(_app(tmp_path))
    mid, rev = _replayed(c)
    _ask(c, mid, "Why was the loitering alert raised?")
    b = _ask(c, mid, "Show me the frames for that alert.", "ask-00002").json()
    assert "D3-1207-000240" in b["answer"]
    s1 = c.get(f"/api/v1/missions/{mid}/summary").json()
    assert s1["cached"] is False and c.get(f"/api/v1/missions/{mid}/summary").json()["cached"]
    db = tmp_path / "data" / "sessions" / f"{c.cookies.get('sid')}.db"
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM analyst_turns").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM summaries").fetchone()[0] == 1
    r = c.post(
        f"/api/v1/missions/{mid}/replay/reset",
        json={"request_id": "rst-00001", "expected_revision": rev},
    )
    assert r.status_code == 200
    assert conn.execute("SELECT COUNT(*) FROM analyst_turns").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM summaries").fetchone()[0] == 0
    after = _ask(c, mid, "Show me the frames for that alert.", "ask-00003").json()
    assert "D3-1207-000240" not in after["answer"]  # nothing to follow up on after reset
    assert (
        "No frames have been processed"
        in c.get(f"/api/v1/missions/{mid}/summary").json()["sentence"]
    )


def test_ownership_origin_and_bounds(tmp_path):
    app = _app(tmp_path)
    owner, other = TestClient(app), TestClient(app)
    mid, _ = _replayed(owner)
    assert _ask(other, mid, "hi").status_code == 404
    assert other.get(f"/api/v1/missions/{mid}/summary").status_code == 404
    assert _ask(owner, mid, "hi", headers={"Origin": "https://evil.example"}).status_code == 403
    assert _ask(owner, mid, "").status_code == 422
    assert _ask(owner, mid, "x" * 501).status_code == 422
    assert _ask(owner, mid, "hi", rid="bad id!").status_code == 422
    extra = owner.post(
        Q.format(mid), json={"question": "hi", "request_id": "ask-00001", "mission_id": "x"}
    )
    assert extra.status_code == 422


def test_overlapping_analyst_request_is_refused(tmp_path):
    app = _app(tmp_path)
    c = TestClient(app)
    mid, _ = _replayed(c)
    key = f"analyst:{c.cookies.get('sid')}:{mid}"
    lock = app.state.mission_locks.setdefault(key, threading.Lock())
    lock.acquire()
    try:
        r = _ask(c, mid, "hi")
        assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"
    finally:
        lock.release()


def test_llm_mode_shows_provider_never_model_or_key(tmp_path, caplog):
    fp = FakeProvider([
        calls(tool("get_alert_details", {"rule_id": "night_loitering"})),
        final("The night_loitering alert fired after 100 s at the main gate."),
    ], name="groq", model="openai/gpt-oss-120b")  # fmt: skip
    c = TestClient(_app(tmp_path, fp))
    mid, _ = _replayed(c)
    with caplog.at_level(logging.INFO):
        r = _ask(c, mid, "Why was the loitering alert raised? secret-question-text")
    b = r.json()
    assert (b["mode"], b["provider"], b["fallback_reason"]) == ("llm", "groq", None)
    assert b["rounds"] == 2 and b["tool_calls"] == 1 and b["input_tokens"] > 0
    assert "gpt-oss" not in r.text and "claude-" not in r.text
    logs = caplog.text
    assert "provider=groq" in logs and "gpt-oss" not in logs and "secret-question-text" not in logs


def test_provider_failure_via_api_is_an_honest_fallback(tmp_path):
    from sentinel.providers import ProviderFailure

    c = TestClient(_app(tmp_path, FakeProvider([ProviderFailure("rate_limited", 12.0)])))
    mid, _ = _replayed(c, "D2")
    b = _ask(c, mid, "How many vehicle entries were observed?").json()
    assert (b["mode"], b["provider"], b["fallback_reason"], b["retry_after_s"]) == (
        "deterministic", None, "rate_limited", 12.0)  # fmt: skip
    assert "4 observed entry episode" in b["answer"]


def test_transient_summary_fallback_is_not_cached(tmp_path):
    from sentinel.providers import ProviderFailure

    fp = FakeProvider([ProviderFailure("busy"), final("One sentence about E0001.")])
    c = TestClient(_app(tmp_path, fp))
    mid, _ = _replayed(c)
    s1 = c.get(f"/api/v1/missions/{mid}/summary").json()
    assert s1["fallback_reason"] == "busy" and not s1["cached"]
    s2 = c.get(f"/api/v1/missions/{mid}/summary").json()
    assert s2["mode"] == "llm" and s2["provider"] == "anthropic" and not s2["cached"]
    assert c.get(f"/api/v1/missions/{mid}/summary").json()["cached"]


@pytest.mark.parametrize("path", ["/api/v1/missions/nope/summary"])
def test_unknown_mission_summary_is_404(tmp_path, path):
    assert TestClient(_app(tmp_path)).get(path).status_code == 404
