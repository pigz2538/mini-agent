"""LLM client abstraction (Protocol)."""

from __future__ import annotations

from typing import Any, Protocol

from ..runtime.models import LLMMessage, LLMResponse


class LLMClient(Protocol):
    """Minimal async completion interface used by the Agent Runtime."""

    async def complete(
        self,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse: ...


class LLMError(Exception):
    """Base class for LLM failures."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


class LLMTimelimitError(LLMError):
    def __init__(self, message: str = "LLM request timed out"):
        super().__init__("LLM_TIMEOUT", message)


class LLMAPIConflictError(LLMError):
    def __init__(self, message: str = "LLM API error"):
        super().__init__("LLM_API_ERROR", message)


class LLMInvalidResponseError(LLMError):
    def __init__(self, message: str = "LLM returned an invalid response"):
        super().__init__("LLM_INVALID_RESPONSE", message)