from pathlib import Path

import pytest

from sentinel.repository import Repository, connect


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    r = Repository(connect(tmp_path / "s.db", 25 * 1024 * 1024))
    yield r
    r.conn.close()


@pytest.fixture(autouse=True)
def offline_llm(monkeypatch):
    """Tests never reach a real provider: apps built without an explicit runtime get LLM-off,
    and constructing a real provider adapter fails loudly. Fakes live in tests/fakes.py."""
    import sentinel.api.main as main
    from sentinel import agent, providers

    def no_real(*a, **k):
        raise AssertionError("real LLM provider constructed in a test")

    monkeypatch.setattr(providers.AnthropicProvider, "__init__", no_real)
    monkeypatch.setattr(providers.GroqProvider, "__init__", no_real)
    monkeypatch.setattr(
        main,
        "build_runtime",
        lambda s, d: agent.LLMRuntime(None, "llm_disabled", 0.0, agent.SpendLedger(None)),
    )
