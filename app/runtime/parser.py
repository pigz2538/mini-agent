"""Decision parsing: turn an LLMResponse into an AgentDecision.

This converts provider-agnostic LLM output (content + native tool_calls) into
the Runtime's own AgentDecision protocol.
"""

from __future__ import annotations

import json
from typing import Any

from .models import AgentDecision, LLMResponse, ToolCall


class DecisionParseError(Exception):
    """Raised when an LLM response cannot be parsed into a decision."""


def parse_decision(llm_response: LLMResponse) -> AgentDecision:
    """Parse an LLMResponse into an AgentDecision.

    Native tool calls (OpenAI-compatible format) are used when present.
    A textual response with no tool calls is treated as a final answer.
    """
    reasoning = getattr(llm_response, "reasoning", None)

    if llm_response.has_tool_calls:
        tool_calls = [_parse_tool_call(tc) for tc in llm_response.tool_calls]
        if not tool_calls:
            raise DecisionParseError("LLM emitted tool_calls but none were parsed")
        return AgentDecision(
            type="tool_call", tool_calls=tool_calls, reasoning=reasoning
        )

    content = (llm_response.content or "").strip()
    if not content:
        raise DecisionParseError(
            "LLM response had no content and no tool calls"
        )
    return AgentDecision(type="final", answer=content, reasoning=reasoning)


def _parse_tool_call(raw: dict[str, Any]) -> ToolCall:
    """Parse a single native tool call dict.

    Expected shape (OpenAI-compatible):
        { "id": "...", "function": { "name": "...", "arguments": "..." } }
    """
    fn = raw.get("function") or {}
    name = fn.get("name") or raw.get("name")
    raw_args = fn.get("arguments") or raw.get("arguments") or "{}"

    if not name:
        raise DecisionParseError("tool call missing function name")

    if isinstance(raw_args, dict):
        arguments = raw_args
    elif isinstance(raw_args, str):
        try:
            arguments = json.loads(raw_args) if raw_args.strip() else {}
        except json.JSONDecodeError:
            arguments = {}
    else:
        arguments = {}

    if not isinstance(arguments, dict):
        raise DecisionParseError(
            f"tool call '{name}' arguments must be an object"
        )

    return ToolCall(
        id=str(raw.get("id") or ""),
        name=str(name),
        arguments=arguments,
    )