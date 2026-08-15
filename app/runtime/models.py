"""Core data models for the Agent Runtime.

These are the Runtime's own protocol types. LLM provider responses must be
converted into these types by an adapter, so provider specifics never leak
into the Agent Loop.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

# --------------------------------------------------------------------------- #
# Error model
# --------------------------------------------------------------------------- #


@dataclass
class ToolError(Exception):
    code: str
    message: str

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


# --------------------------------------------------------------------------- #
# Tool protocol types
# --------------------------------------------------------------------------- #


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters_schema: dict[str, Any]
    handler: Any  # async callable(**kwargs) -> Any
    timeout: float | None = None  # override default timeout

    def to_openai_schema(self) -> dict[str, Any]:
        """Format for the DeepSeek / OpenAI native tool-calling API."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters_schema,
            },
        }


@dataclass
class ToolResult:
    tool_call_id: str
    name: str
    ok: bool
    data: Any | None = None
    error: ToolError | None = None
    duration_ms: float = 0.0
    compensation: dict | None = None

    def to_observation(self) -> str:
        """Serialize a ToolResult into the text injected back to the model."""
        if self.ok:
            return f"[tool {self.name}] {_json(self.data)}"
        assert self.error is not None
        return (
            f"[tool {self.name}] failed: "
            f"{self.error.code} {_json(self.error.to_dict())}"
        )


# --------------------------------------------------------------------------- #
# LLM protocol types
# --------------------------------------------------------------------------- #


@dataclass
class LLMMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    tool_call_id: str | None = None


@dataclass
class LLMResponse:
    content: str | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    reasoning: str | None = None
    usage: dict[str, Any] | None = None

    @property
    def has_tool_calls(self) -> bool:
        return bool(self.tool_calls)


# --------------------------------------------------------------------------- #
# Decision protocol (what the Agent Loop consumes)
# --------------------------------------------------------------------------- #


@dataclass
class AgentDecision:
    type: Literal["final", "tool_call"]
    answer: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    reasoning: str | None = None


@dataclass
class AgentResponse:
    text: str
    turn_id: str | None = None
    finished: bool = True
    failed_safely: bool = False


# --------------------------------------------------------------------------- #
# Session / context types
# --------------------------------------------------------------------------- #


@dataclass
class SessionRecord:
    id: str
    user_id: str
    title: str
    summary: str
    status: str
    created_at: str
    updated_at: str


@dataclass
class RuntimeContext:
    user_id: str
    session_id: str
    turn_id: str
    step_id: int
    conversation_summary: str = ""
    recent_messages: list[LLMMessage] = field(default_factory=list)
    session_state: dict[str, Any] = field(default_factory=dict)
    available_tools: list[ToolDefinition] = field(default_factory=list)


def _json(obj: Any) -> str:
    import json

    try:
        return json.dumps(obj, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(obj)