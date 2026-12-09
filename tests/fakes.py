"""Scripted fake LLM provider. Tests only; never used or presented as live AI."""

from __future__ import annotations

import time
from collections.abc import Callable

from sentinel.providers import ProviderFailure, Reply, ToolCall


def tool(name: str, args: dict | str, cid: str = "c1") -> ToolCall:
    return ToolCall(cid, name, args)


def calls(*c: ToolCall, inp: int = 1000, out: int = 50) -> Reply:
    return Reply("", list(c), "tool_use", inp, out)


def final(text: str, inp: int = 1200, out: int = 80) -> Reply:
    return Reply(text, [], "end", inp, out)


class FakeProvider:
    """Each call() consumes one scripted step: a Reply, a ProviderFailure, or a callable."""

    def __init__(self, steps: list, name: str = "anthropic", model: str = "claude-haiku-5-5",
                 delay_s: float = 0.0):  # fmt: skip
        self.name = name
        self.model = model  # used only as a price key; never shown
        self.steps = list(steps)
        self.delay_s = delay_s
        self.calls = 0
        self.results: list[list[tuple[ToolCall, str, bool]]] = []
        self.system: str | None = None
        self.framed: str | None = None
        self.tool_names: list[str] = []

    def start(self, system: str, context: list[tuple[str, str]], question: str) -> list:
        self.system, self.framed, self.context = system, question, context
        return [{"role": "user", "content": question}]

    def call(self, transcript: list, tools, max_tokens: int, timeout: float) -> Reply:
        self.calls += 1
        self.tool_names = [t.name for t in tools]
        self.max_tokens, self.timeout = max_tokens, timeout
        if self.delay_s:
            time.sleep(self.delay_s)
        step = self.steps.pop(0) if self.steps else final("done")
        if isinstance(step, ProviderFailure):
            raise step
        if isinstance(step, Callable):
            step = step(self)
        transcript.append({"role": "assistant", "content": step.text})
        return step

    def add_results(self, transcript: list, results) -> None:
        self.results.append(results)
        transcript.append({"role": "tool", "content": [r[1] for r in results]})
