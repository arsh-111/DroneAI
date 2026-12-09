from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sentinel.api.main import create_app
from sentinel.config import Settings


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>shell</html>")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path.parent / "secret.txt").write_text("outside")
    return TestClient(create_app(static_dir=tmp_path, data_dir=tmp_path / "data"))


def test_health_is_sanitized(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {
        "status", "version", "reasoning_mode", "reasoning_provider", "reasoning_reason"
    }  # fmt: skip
    assert body["status"] == "ok"
    # Offline test runtime: deterministic, with a static reason; never a model ID or key.
    assert body["reasoning_mode"] == "deterministic" and body["reasoning_provider"] is None
    assert body["reasoning_reason"]
    assert r.headers["X-Request-ID"]


def test_unknown_api_route_is_json_404(client: TestClient):
    for method in ("get", "post"):
        r = getattr(client, method)("/api/v1/nope")
        assert r.status_code == 404
        body = r.json()["error"]
        assert body["code"] == "not_found"
        assert body["request_id"] == r.headers["X-Request-ID"]


def test_static_asset_served(client: TestClient):
    r = client.get("/assets/app.js")
    assert r.status_code == 200
    assert "console.log" in r.text


def test_missing_asset_is_real_404(client: TestClient):
    r = client.get("/assets/missing.js")
    assert r.status_code == 404
    assert "shell" not in r.text


def test_deep_link_returns_spa_shell(client: TestClient):
    for path in ("/", "/incidents", "/missions/abc/frames"):
        r = client.get(path)
        assert r.status_code == 200
        assert "shell" in r.text


def test_path_traversal_blocked(client: TestClient):
    r = client.get("/..%2fsecret.txt")
    assert "outside" not in r.text


def test_settings_repr_hides_keys_and_llm_needs_a_cap():
    s = Settings(
        anthropic_api_key="sk-ant-test-value",
        anthropic_model="m",
        groq_api_key="gsk-test-value",
        llm_provider="anthropic",
        llm_spend_cap_usd=0.0,
    )
    assert "sk-ant-test-value" not in repr(s) and "gsk-test-value" not in repr(s)
    assert not s.llm_configured  # no spend cap -> LLM mode off (D-024)
    assert Settings(
        anthropic_api_key="k", anthropic_model="m", llm_provider="anthropic", llm_spend_cap_usd=1.0
    ).llm_configured
