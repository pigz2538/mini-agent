"""Shared test helpers, including a scripted FakeLLM.

The FakeLLM lets us drive a scripted sequence of LLM decisions so the Agent
Loop can be tested deterministically without any real API call.
"""

from __future__ import annotations

from typing import Any

from app.runtime.models import LLMMessage, LLMResponse


class FakeLLM:
    """A scripted LLM returning a queue of responses.

    Each queued item is either:
      - ("final", "the answer text")
      - ("tool", [{"name": "...", "arguments": {...}}, ...])
      - ("raw", LLMResponse)
    If the queue is empty, returns a default final "OK".
    """

    def __init__(self, script: list[tuple] | None = None, calls: list | None = None):
        self.script = list(script or [])
        self.calls = calls if calls is not None else []
        self._idx = 0
        self.supports_summarize = True
        # used when complete() is invoked with tools=None (the summarizer)
        self.summary_response = "已压缩的历史摘要"

    def queue(self, item: tuple) -> "FakeLLM":
        self.script.append(item)
        return self

    async def complete(self, messages, tools=None):
        self.calls.append({"messages": messages, "tools": tools})
        if tools is None:
            # summarization call
            return LLMResponse(content=self.summary_response)
        if self._idx < len(self.script):
            item = self.script[self._idx]
            self._idx += 1
        else:
            item = ("final", "OK")

        kind = item[0]
        if kind == "final":
            return LLMResponse(content=item[1])
        if kind == "tool":
            tcs = [
                {
                    "id": f"call_{i}",
                    "function": {"name": tc["name"], "arguments": tc.get("arguments", {})},
                }
                for i, tc in enumerate(item[1])
            ]
            return LLMResponse(content=None, tool_calls=tcs)
        if kind == "raw":
            return item[1]
        raise ValueError(f"unknown script item: {kind}")

    def is_empty(self) -> bool:
        return self._idx >= len(self.script)


def tool_item(name: str, arguments: dict) -> tuple:
    return ("tool", [{"name": name, "arguments": arguments}])


def final_item(text: str = "done") -> tuple:
    return ("final", text)


def raw_response_with_reasoning(content: str, reasoning: str) -> LLMResponse:
    return LLMResponse(content=content, reasoning=reasoning)


def build_test_app(**kwargs):
    """Build a MiniAgentApp with a FakeLLM injected. See conftest for details."""
    from app.main import MiniAgentApp

    return MiniAgentApp(**kwargs)