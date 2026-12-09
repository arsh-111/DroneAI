"""LLM provider adapters behind one interface. The loop, tools, caps and fallback live in agent.py.

Each adapter owns its native transcript format; the agent only sees `Reply` and `ToolCall`.
SDK retries are disabled (max_retries=0) so wall clock and spend stay bounded; every SDK error is
mapped to a `ProviderFailure` with a fallback_reason. Keys and model IDs are never logged.

Verified 2026-12-09 against the installed SDKs (anthropic 2.18.0, groq 1.7.0) and the official docs:
- Anthropic Messages: tools[{name, description, input_schema}], tool_use / tool_result blocks,
  output_config.effort, stop_reason in {end_turn, tool_use, max_tokens, refusal, ...}.
- Groq chat completions (https://console.groq.com/docs/api-reference, /docs/tool-use,
  /docs/reasoning): max_completion_tokens (max_tokens is deprecated); tools[{type: function,
  function: {name, description, parameters}}]; tool_choice "auto"; parallel_tool_calls (gpt-oss
  models do not support parallel calls, so False); assistant tool_calls[{id, type, function:
  {name, arguments: JSON string}}]; results as {role: tool, tool_call_id, name, content};
  gpt-oss: reasoning_effort in {low, medium, high}, include_reasoning=False (reasoning_format is
  not supported on gpt-oss); usage.prompt_tokens / completion_tokens.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from sentinel.tools import Tool


@dataclass
class ToolCall:
    id: str
    name: str
    args: Any  # dict (Anthropic) or JSON string (Groq); validated by tools.run_tool


@dataclass
class Reply:
    text: str
    calls: list[ToolCall]
    stop: str  # end | tool_use | max_tokens | refusal | other
    input_tokens: int
    output_tokens: int


@dataclass
class ProviderFailure(Exception):
    reason: str  # a fallback_reason value
    retry_after_s: float | None = None
    detail: str = field(default="", repr=False)


class Provider(Protocol):
    name: str  # "anthropic" | "groq" (shown to users); the model ID is never shown
    model: str

    def start(self, system: str, context: list[tuple[str, str]], question: str) -> list: ...

    def call(
        self, transcript: list, tools: list[Tool], max_tokens: int, timeout: float
    ) -> Reply: ...

    def add_results(self, transcript: list, results: list[tuple[ToolCall, str, bool]]) -> None: ...


def _detail(exc: Exception) -> str:
    """Status code + API error type + short message for logs. Error bodies carry no credentials."""
    body = getattr(exc, "body", None)
    err = body.get("error", {}) if isinstance(body, dict) else {}
    etype = err.get("type") if isinstance(err, dict) else None
    msg = (err.get("message") if isinstance(err, dict) else None) or str(exc)
    return f"{getattr(exc, 'status_code', '?')} {etype or ''} {msg[:200]}".strip()


def _retry_after(exc: Exception) -> float | None:
    try:
        v = exc.response.headers.get("retry-after")  # type: ignore[attr-defined]
        return float(v) if v is not None else None
    except (AttributeError, ValueError):
        return None


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, model: str, effort: str, timeout: float):
        import anthropic

        self._sdk = anthropic
        self.model = model
        self._effort = effort
        self._client = anthropic.Anthropic(api_key=api_key, max_retries=0, timeout=timeout)

    def start(self, system: str, context: list[tuple[str, str]], question: str) -> list:
        self._system = system
        msgs: list[dict] = []
        for q, a in context:
            msgs += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        return [*msgs, {"role": "user", "content": question}]

    def call(self, transcript: list, tools: list[Tool], max_tokens: int, timeout: float) -> Reply:
        sdk = self._sdk
        try:
            r = self._client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=self._system,
                messages=transcript,
                tools=[
                    {"name": t.name, "description": t.description, "input_schema": t.schema()}
                    for t in tools
                ],
                output_config={"effort": self._effort},
                timeout=timeout,
            )
        except sdk.APITimeoutError as e:
            raise ProviderFailure("timeout") from e
        except sdk.RateLimitError as e:
            raise ProviderFailure("rate_limited", _retry_after(e)) from e
        except (sdk.AuthenticationError, sdk.PermissionDeniedError) as e:
            raise ProviderFailure("auth_error") from e
        except sdk.APIConnectionError as e:
            raise ProviderFailure("provider_unreachable") from e
        except sdk.APIStatusError as e:
            raise ProviderFailure("provider_error", detail=_detail(e)) from e
        transcript.append({"role": "assistant", "content": r.content})  # thinking blocks kept as-is
        stop = {"end_turn": "end", "stop_sequence": "end", "tool_use": "tool_use",
                "max_tokens": "max_tokens", "refusal": "refusal"}.get(r.stop_reason or "", "other")  # fmt: skip
        return Reply(
            text="".join(b.text for b in r.content if b.type == "text"),
            calls=[ToolCall(b.id, b.name, b.input) for b in r.content if b.type == "tool_use"],
            stop=stop,
            input_tokens=r.usage.input_tokens,
            output_tokens=r.usage.output_tokens,
        )

    def add_results(self, transcript: list, results: list[tuple[ToolCall, str, bool]]) -> None:
        # All results of one assistant turn go back in a single user message.
        transcript.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c.id, "content": content, "is_error": err}
            for c, content, err in results
        ]})  # fmt: skip


class GroqProvider:
    name = "groq"

    def __init__(self, api_key: str, model: str, effort: str, timeout: float):
        import groq

        self._sdk = groq
        self.model = model
        self._effort = effort
        self._client = groq.Groq(api_key=api_key, max_retries=0, timeout=timeout)

    def start(self, system: str, context: list[tuple[str, str]], question: str) -> list:
        msgs: list[dict] = [{"role": "system", "content": system}]
        for q, a in context:
            msgs += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        return [*msgs, {"role": "user", "content": question}]

    def call(self, transcript: list, tools: list[Tool], max_tokens: int, timeout: float) -> Reply:
        sdk = self._sdk
        try:
            r = self._client.chat.completions.create(
                model=self.model,
                messages=transcript,
                tools=[
                    {
                        "type": "function",
                        "function": {
                            "name": t.name,
                            "description": t.description,
                            "parameters": t.schema(),
                        },
                    }
                    for t in tools
                ],  # fmt: skip
                tool_choice="auto",
                parallel_tool_calls=False,
                max_completion_tokens=max_tokens,
                reasoning_effort=self._effort,
                include_reasoning=False,
                timeout=timeout,
            )
        except sdk.APITimeoutError as e:
            raise ProviderFailure("timeout") from e
        except sdk.RateLimitError as e:
            raise ProviderFailure("rate_limited", _retry_after(e)) from e
        except (sdk.AuthenticationError, sdk.PermissionDeniedError) as e:
            raise ProviderFailure("auth_error") from e
        except sdk.APIConnectionError as e:
            raise ProviderFailure("provider_unreachable") from e
        except (sdk.UnprocessableEntityError, sdk.BadRequestError) as e:
            # Groq returns 400/422 when the model emits a malformed tool call.
            raise ProviderFailure("invalid_output", detail=_detail(e)) from e
        except sdk.APIStatusError as e:
            raise ProviderFailure("provider_error", detail=_detail(e)) from e
        choice = r.choices[0]
        msg = choice.message
        calls = [
            ToolCall(c.id, c.function.name, c.function.arguments) for c in msg.tool_calls or []
        ]
        turn: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
        if calls:
            turn["tool_calls"] = [
                {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.args}}
                for c in calls
            ]
        transcript.append(turn)  # reasoning text (if any) is never kept or shown
        stop = {"stop": "end", "tool_calls": "tool_use", "length": "max_tokens"}.get(
            choice.finish_reason or "", "other"
        )
        if stop == "other" and calls:
            stop = "tool_use"
        usage = r.usage
        return Reply(
            text=msg.content or "",
            calls=calls,
            stop=stop,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )

    def add_results(self, transcript: list, results: list[tuple[ToolCall, str, bool]]) -> None:
        for c, content, err in results:
            transcript.append({"role": "tool", "tool_call_id": c.id, "name": c.name,
                               "content": ("ERROR: " + content) if err else content})  # fmt: skip
