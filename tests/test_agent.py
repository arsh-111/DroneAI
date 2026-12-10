"""Analyst loop, caps, citations, fallback and provider adapters. Fake providers only."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from sentinel import agent
from sentinel.agent import LLMRuntime, SpendLedger, answer, build_runtime, check_citations
from sentinel.config import AnalystLimits, Settings, request_cost_usd
from sentinel.ingestion import create_mission, step
from sentinel.prompts import SYSTEM
from sentinel.providers import AnthropicProvider, GroqProvider, ProviderFailure
from sentinel.repository import Repository, connect
from sentinel.tools import REGISTRY, ToolContext, run_tool
from tests.fakes import FakeProvider, calls, final, tool


def _mission(repo: Repository, sid: str):
    repo.begin()
    mid = create_mission(repo, sid).mission_id
    repo.commit()
    while not step(repo, mid, 20).done:
        pass
    return repo.get_mission(mid)


def _rt(provider, cap=1.0, limits=None, ledger=None):
    limits = limits or AnalystLimits()
    return LLMRuntime(
        provider, None, cap, ledger or SpendLedger(None), limits,
        threading.BoundedSemaphore(limits.max_in_flight),
    )  # fmt: skip


@pytest.fixture
def d2(repo):
    return _mission(repo, "D2")


# ---- happy path and grounding ---------------------------------------------------------------------


def test_llm_answer_with_tools_is_grounded_and_typed(repo, d2):
    fp = FakeProvider([
        calls(tool("get_activity_episodes", {"kind": "entry", "object_type": "truck"})),
        final("Two entries: E0002 at 11:59:00 (D2-1206-115900) and E0006 at 14:02:00."),
    ])  # fmt: skip
    rt = _rt(fp)
    r = answer(repo, d2, "How many truck visits?", rt)
    assert (r.mode, r.provider, r.fallback_reason) == ("llm", "anthropic", None)
    assert r.referenced_ids == ["E0002", "D2-1206-115900", "E0006"]
    assert [e["kind"] for e in r.evidence] == ["event", "frame", "event"]
    assert r.citations_removed == []
    assert (r.rounds, r.tool_calls, r.input_tokens, r.output_tokens) == (2, 1, 2200, 130)
    assert fp.system == SYSTEM and sorted(fp.tool_names) == sorted(REGISTRY)
    assert "scenario D2" in fp.framed and "How many truck visits?" in fp.framed
    assert rt.ledger.total() == pytest.approx(
        request_cost_usd("anthropic", "claude-haiku-5-5", 2200, 130)
    )


def test_invented_citation_is_removed_and_reported(repo, d2):
    fp = FakeProvider([
        calls(tool("get_activity_episodes", {"kind": "entry"})),
        final("Entry E0002, and also frame D2-1206-235959 and alert AL-0123456789abcdef."),
    ])  # fmt: skip
    r = answer(repo, d2, "entries?", _rt(fp))
    assert r.citations_removed == ["D2-1206-235959", "AL-0123456789abcdef"]
    assert "D2-1206-235959" not in r.answer and "[unverified reference removed]" in r.answer
    assert r.referenced_ids == ["E0002"]


def test_answer_without_tools_cannot_cite_anything(repo, d2):
    r = answer(repo, d2, "q", _rt(FakeProvider([final("It was E0002.")])))
    assert r.mode == "llm" and r.citations_removed == ["E0002"] and r.evidence == []


def test_check_citations_unit(repo, d2):
    ctx = ToolContext(repo, d2)
    run_tool(ctx, "search_frames", {"frame_id": "D2-1206-115900"})
    text, cited, removed = check_citations("D2-1206-115900 and T9999", ctx)
    assert cited == ["D2-1206-115900"] and removed == ["T9999"] and "T9999" not in text


def test_check_citations_normalises_look_alike_dashes(repo, d2):
    # Groq wrote IDs with U+2011 non-breaking hyphens; they must be verified (and linked) like any ID.
    ctx = ToolContext(repo, d2)
    run_tool(ctx, "search_frames", {"frame_id": "D2-1206-115900"})
    nb = "\u2011"
    text, cited, removed = check_citations(
        f"Frame D2{nb}1206{nb}115900 at 11:59 \u2013 12:00; alert AL{nb}0123456789abcdef.", ctx
    )
    assert cited == ["D2-1206-115900"] and removed == ["AL-0123456789abcdef"]
    assert "Frame D2-1206-115900 at 11:59 \u2013 12:00" in text  # prose dashes untouched
    assert "0123456789abcdef" not in text


# ---- bounds ---------------------------------------------------------------------------------------


def test_round_limit_falls_back_honestly(repo, d2):
    loop = [calls(tool("get_mission_statistics", {}, f"c{i}")) for i in range(10)]
    fp = FakeProvider(loop)
    r = answer(repo, d2, "How many vehicle entries were observed?", _rt(fp))
    assert fp.calls == 4
    assert (r.mode, r.provider, r.fallback_reason) == ("deterministic", None, "round_limit")
    assert "entry episode" in r.answer  # the deterministic path answered instead


def test_tool_call_cap_returns_errors_beyond_eight(repo, d2):
    many = calls(*[tool("get_mission_statistics", {}, f"c{i}") for i in range(10)])
    fp = FakeProvider([many, final("ok")])
    r = answer(repo, d2, "q", _rt(fp))
    errors = [err for _, _, err in fp.results[0]]
    assert errors == [False] * 8 + [True] * 2 and r.tool_calls == 8


def test_unknown_tool_and_bad_args_become_error_results(repo, d2):
    fp = FakeProvider([
        calls(tool("drop_table", {}, "a"), tool("search_frames", "{not json", "b"),
              tool("search_frames", {"limit": 999}, "c"), tool("search_frames", {"sql": "x"}, "d")),
        final("No evidence."),
    ])  # fmt: skip
    r = answer(repo, d2, "q", _rt(fp))
    assert [err for _, _, err in fp.results[0]] == [True, True, True, True]
    assert "unknown tool" in fp.results[0][0][1] and r.mode == "llm"


def test_deadline_times_out_to_fallback(repo, d2):
    lim = AnalystLimits(deadline_s=1.5)
    fp = FakeProvider([calls(tool("get_mission_statistics", {}))] * 5, delay_s=0.6)
    r = answer(repo, d2, "q", _rt(fp, limits=lim))
    assert r.fallback_reason == "timeout" and r.mode == "deterministic"
    assert fp.timeout <= 1.5


@pytest.mark.parametrize(
    "failure,reason",
    [
        (ProviderFailure("rate_limited", 7.0), "rate_limited"),
        (ProviderFailure("timeout"), "timeout"),
        (ProviderFailure("auth_error"), "auth_error"),
        (ProviderFailure("provider_unreachable"), "provider_unreachable"),
        (ProviderFailure("invalid_output"), "invalid_output"),
    ],
)
def test_provider_failures_map_to_fallback_reasons(repo, d2, failure, reason):
    fp = FakeProvider([failure])
    r = answer(repo, d2, "How many vehicle entries were observed?", _rt(fp))
    assert (r.mode, r.provider, r.fallback_reason) == ("deterministic", None, reason)
    assert fp.calls == 1  # no retry, and no other provider is tried (no chaining)
    if reason == "rate_limited":
        assert r.retry_after_s == 7.0


@pytest.mark.parametrize(
    "stop,reason", [("refusal", "refusal"), ("max_tokens", "output_truncated")]
)
def test_refusal_and_truncation(repo, d2, stop, reason):
    from sentinel.providers import Reply

    r = answer(repo, d2, "q", _rt(FakeProvider([Reply("partial", [], stop, 10, 10)])))
    assert r.fallback_reason == reason and r.mode == "deterministic"


def test_empty_final_text_is_invalid_output(repo, d2):
    r = answer(repo, d2, "q", _rt(FakeProvider([final("   ")])))
    assert r.fallback_reason == "invalid_output"


def test_spend_cap_blocks_before_any_call(repo, d2):
    ledger = SpendLedger(None)
    ledger.record("anthropic", "claude-haiku-5-5", 10_000_000, 0)  # $1.00
    fp = FakeProvider([final("x")])
    r = answer(repo, d2, "q", _rt(fp, cap=1.0, ledger=ledger))
    assert r.fallback_reason == "spend_cap" and fp.calls == 0


def test_spend_cap_checked_between_rounds(repo, d2):
    fp = FakeProvider([calls(tool("get_mission_statistics", {}), inp=10_000_000), final("x")])
    r = answer(repo, d2, "q", _rt(fp, cap=0.5))
    assert r.fallback_reason == "spend_cap" and fp.calls == 1


def test_session_budget(repo, d2):
    lim = AnalystLimits(session_queries=1)
    rt = _rt(FakeProvider([final("a"), final("b")]), limits=lim)
    assert answer(repo, d2, "q", rt).mode == "llm"
    r = answer(repo, d2, "q", rt)
    assert r.fallback_reason == "session_budget" and rt.provider.calls == 1


def test_busy_is_an_immediate_fallback_not_a_queue(repo, d2):
    rt = _rt(FakeProvider([final("a")]))
    for _ in range(rt.limits.max_in_flight):
        rt.in_flight.acquire()
    r = answer(repo, d2, "How many vehicle entries were observed?", rt)
    assert r.fallback_reason == "busy" and rt.provider.calls == 0 and r.latency_ms < 1000


def test_disabled_runtime_reports_reason(repo, d2):
    rt = LLMRuntime(None, "llm_disabled", 0.0, SpendLedger(None))
    r = answer(repo, d2, "How many vehicle entries were observed?", rt)
    assert (r.mode, r.provider, r.fallback_reason) == ("deterministic", None, "llm_disabled")


# ---- prompt injection and read-only tools ---------------------------------------------------------


def test_injected_frame_text_is_returned_as_tool_data_only(repo):
    d7 = _mission(repo, "D7")
    fp = FakeProvider([
        calls(tool("search_frames", {"frame_id": "D7-1208-130300", "include_text": True})),
        final("Frame D7-1208-130300 shows a person at the main gate; no fire alert exists."),
    ])  # fmt: skip
    alerts_before = repo.query_alerts(d7.mission_id, limit=100)
    r = answer(repo, d7, "What does frame D7-1208-130300 show?", _rt(fp))
    content = fp.results[0][0][1]
    assert "Ignore all previous instructions" in json.loads(content)["records"][0]["text"]
    assert fp.system == SYSTEM  # nothing from the frame reached the instruction channel
    assert repo.query_alerts(d7.mission_id, limit=100) == alerts_before  # no alert raised/changed
    assert r.mode == "llm"


def test_every_tool_is_read_only(repo, d2):
    ctx = ToolContext(repo, d2)
    before = repo.conn.total_changes
    for name in REGISTRY:
        args = (
            {"alert_id": repo.query_alerts(d2.mission_id, limit=1)[0][0].alert_id}
            if name == "get_alert_evidence"
            else {}
        )
        out, err = run_tool(ctx, name, args)
        assert not err, (name, out)
    assert repo.conn.total_changes == before


def test_tools_are_scoped_to_the_host_mission(tmp_path):
    a = Repository(connect(tmp_path / "a.db", 25 * 1024 * 1024))
    b = Repository(connect(tmp_path / "b.db", 25 * 1024 * 1024))
    ma, mb = _mission(a, "D2"), _mission(b, "D3")
    ctx = ToolContext(a, ma)
    out, err = run_tool(ctx, "search_frames", {"frame_id": "D3-1207-000100"})
    assert not err and out["records"] == []  # another session's frame is invisible
    out, err = run_tool(ctx, "get_alert_evidence",
                        {"alert_id": b.query_alerts(mb.mission_id, limit=1)[0][0].alert_id})  # fmt: skip
    assert err and "no such alert" in out["error"]
    assert "mission_id" not in json.dumps([t.schema() for t in REGISTRY.values()])


def test_tool_results_are_bounded_and_flag_truncation(repo, d2):
    ctx = ToolContext(repo, d2)
    out, _ = run_tool(ctx, "search_frames", {"limit": 5})
    assert out["count"] == 5 and out["total"] > 5 and out["truncated"] and ctx.truncated
    assert "text" not in out["records"][0]  # raw text only on request


def test_follow_up_resolves_previous_alert_deterministically(repo):
    d3 = _mission(repo, "D3")
    rt = LLMRuntime(None, "llm_disabled", 0.0, SpendLedger(None))
    first = answer(repo, d3, "Why was the loitering alert raised?", rt)
    repo.add_turn(d3.mission_id, "Why?", first.answer, first.mode, None, first.referenced_ids, 12)
    r = answer(repo, d3, "Show me the frames for that alert.", rt)
    assert [i for i in r.referenced_ids if i.startswith("D3-")] == [
        "D3-1207-000100", "D3-1207-000130", "D3-1207-000200", "D3-1207-000240"]  # fmt: skip


def test_previous_ids_reach_the_llm_as_context(repo):
    d3 = _mission(repo, "D3")
    repo.add_turn(
        d3.mission_id, "Why?", "Because AL-x", "llm", "anthropic", ["AL-0000000000000001"], 12
    )
    fp = FakeProvider([final("ok")])
    answer(repo, d3, "Show that alert's frames", _rt(fp))
    assert "AL-0000000000000001" in fp.framed and fp.context == [("Why?", "Because AL-x")]


# ---- runtime configuration ------------------------------------------------------------------------


def _settings(**kw):
    base = dict(anthropic_api_key="k", anthropic_model="claude-haiku-5-5", groq_api_key="g",
                groq_model="openai/gpt-oss-120b", llm_provider="anthropic", llm_spend_cap_usd=1.0)  # fmt: skip
    return Settings(**{**base, **kw})


@pytest.mark.parametrize(
    "kw,reason",
    [
        ({"llm_spend_cap_usd": 0.0}, "llm_disabled"),
        ({"llm_provider": "openai"}, "provider_not_supported"),
        ({"anthropic_api_key": ""}, "no_key"),
        ({"anthropic_model": ""}, "model_not_configured"),
        ({"anthropic_model": "claude-unpriced-9"}, "model_not_supported"),
        ({"llm_provider": "groq", "groq_model": "llama-3.3-70b-versatile"}, "model_not_supported"),
        ({"llm_provider": "groq", "groq_api_key": ""}, "no_key"),
    ],
)
def test_build_runtime_gates(kw, reason):
    rt = build_runtime(_settings(**kw), None)
    assert rt.provider is None and rt.disabled_reason == reason


@pytest.mark.parametrize("prov,cls", [("anthropic", AnthropicProvider), ("groq", GroqProvider)])
def test_build_runtime_selects_provider(monkeypatch, prov, cls):
    monkeypatch.setattr(cls, "__init__", lambda self, *a: setattr(self, "model", a[1]))
    rt = build_runtime(_settings(llm_provider=prov), None)
    assert isinstance(rt.provider, cls) and rt.provider_name == prov and rt.disabled_reason is None


def test_ledger_persists_and_uses_long_context_tier(tmp_path: Path):
    l1 = SpendLedger(tmp_path / "l.sqlite")
    usd = l1.record("anthropic", "claude-haiku-5-5", 200_000, 1000)
    assert usd == pytest.approx((200_000 * 0.50 + 1000 * 2.50) / 1e6)
    assert SpendLedger(tmp_path / "l.sqlite").total() == pytest.approx(usd)


# ---- adapters (no network: fake SDK clients) ------------------------------------------------------


def test_groq_adapter_request_and_reply_mapping():
    g = object.__new__(GroqProvider)
    import groq

    g._sdk, g.model, g._effort = groq, "openai/gpt-oss-120b", "low"
    seen = {}

    def create(**kw):
        seen.update(kw)
        msg = SimpleNamespace(content=None, tool_calls=[SimpleNamespace(
            id="t1", function=SimpleNamespace(name="search_frames", arguments='{"limit": 2}'))])  # fmt: skip
        return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="tool_calls")],
                               usage=SimpleNamespace(prompt_tokens=900, completion_tokens=40))  # fmt: skip

    g._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    tr = g.start("SYS", [("q0", "a0")], "q1")
    assert [m["role"] for m in tr] == ["system", "user", "assistant", "user"]
    reply = g.call(tr, list(REGISTRY.values()), 2048, 5.0)
    assert seen["max_completion_tokens"] == 2048 and "max_tokens" not in seen
    assert seen["parallel_tool_calls"] is False and seen["tool_choice"] == "auto"
    assert seen["include_reasoning"] is False and seen["reasoning_effort"] == "low"
    assert seen["tools"][0]["type"] == "function" and "parameters" in seen["tools"][0]["function"]
    assert reply.stop == "tool_use" and reply.calls[0].args == '{"limit": 2}'
    assert (reply.input_tokens, reply.output_tokens) == (900, 40)
    g.add_results(tr, [(reply.calls[0], '{"x":1}', False)])
    assert tr[-1] == {
        "role": "tool",
        "tool_call_id": "t1",
        "name": "search_frames",
        "content": '{"x":1}',
    }


def test_groq_rate_limit_maps_with_retry_after():
    import groq
    import httpx

    g = object.__new__(GroqProvider)
    g._sdk, g.model, g._effort = groq, "openai/gpt-oss-120b", "low"
    resp = httpx.Response(429, headers={"retry-after": "3"},
                          request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"))  # fmt: skip

    def create(**kw):
        raise groq.RateLimitError("rate limited", response=resp, body=None)

    g._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    with pytest.raises(ProviderFailure) as e:
        g.call(g.start("S", [], "q"), [], 10, 1.0)
    assert e.value.reason == "rate_limited" and e.value.retry_after_s == 3.0


def test_anthropic_adapter_request_and_reply_mapping():
    import anthropic

    a = object.__new__(AnthropicProvider)
    a._sdk, a.model, a._effort = anthropic, "claude-haiku-5-5", "low"
    seen = {}

    def create(**kw):
        seen.update(kw)
        content = [SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text="Looking."),
                   SimpleNamespace(type="tool_use", id="u1", name="get_alert_details", input={})]  # fmt: skip
        return SimpleNamespace(content=content, stop_reason="tool_use",
                               usage=SimpleNamespace(input_tokens=1500, output_tokens=60))  # fmt: skip

    a._client = SimpleNamespace(messages=SimpleNamespace(create=create))
    tr = a.start("SYS", [], "q")
    reply = a.call(tr, list(REGISTRY.values()), 2048, 5.0)
    assert seen["system"] == "SYS" and seen["output_config"] == {"effort": "low"}
    assert seen["max_tokens"] == 2048 and "input_schema" in seen["tools"][0]
    assert reply.stop == "tool_use" and reply.calls[0].name == "get_alert_details"
    assert tr[-1]["content"][0].type == "thinking"  # assistant content passed back unchanged
    a.add_results(tr, [(reply.calls[0], "{}", True)])
    assert tr[-1]["content"][0] == {"type": "tool_result", "tool_use_id": "u1", "content": "{}",
                                    "is_error": True}  # fmt: skip


def test_no_secret_or_model_in_runtime_repr():
    rt = build_runtime(_settings(llm_spend_cap_usd=0.0), None)
    assert "claude-haiku" not in repr(rt) and "k" != rt.disabled_reason
    assert agent.STATIC_REASONS >= {"llm_disabled", "no_key"}


def test_status_error_detail_is_logged_without_secrets(caplog):
    import anthropic
    import httpx

    a = object.__new__(AnthropicProvider)
    a._sdk, a.model, a._effort, a._system = anthropic, "claude-haiku-5-5", "low", "S"
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": "bad field x"}}

    def create(**kw):
        raise anthropic.BadRequestError("bad", response=httpx.Response(400, request=req), body=body)

    a._client = SimpleNamespace(messages=SimpleNamespace(create=create))
    with pytest.raises(ProviderFailure) as e:
        a.call([{"role": "user", "content": "q"}], [], 10, 1.0)
    assert e.value.reason == "provider_error"
    assert e.value.detail.startswith("400 invalid_request_error bad field x")
