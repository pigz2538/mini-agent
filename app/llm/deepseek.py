"""Real DeepSeek LLM adapter using the OpenAI-compatible Chat Completions API.

All HTTP access is routed through this adapter. The Agent Runtime only ever
sees LLMResponse objects.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

import httpx

from ..runtime.models import LLMMessage, LLMResponse
from .base import (
    LLMError,
    LLMInvalidResponseError,
    LLMTimelimitError,
)

OPENAI_TO_DEEPSEEK_ROLE = {
    "system": "system",
    "user": "user",
    "assistant": "assistant",
    "tool": "tool",
}


class DeepSeekClient:
    """Asyncio + httpx client for DeepSeek's OpenAI-compatible endpoint."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
    ) -> None:
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY", "")
        self.base_url = (base_url or os.getenv("DEEPSEEK_BASE_URL")).rstrip("/")
        self.model = model or os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")
        self.timeout = timeout or float(os.getenv("DEEPSEEK_TIMEOUT", "60"))

        if not self.api_key:
            raise LLMError("LLM_API_ERROR", "DEEPSEEK_API_KEY is not configured")

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _to_api_messages(self, messages: list[LLMMessage]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            item: dict[str, Any] = {
                "role": OPENAI_TO_DEEPSEEK_ROLE.get(m.role, "user")
            }
            if m.tool_calls is not None:
                item["tool_calls"] = m.tool_calls
            elif m.tool_call_id is not None:
                item["tool_call_id"] = m.tool_call_id
                item["content"] = m.content or ""
            else:
                item["content"] = m.content or ""
            out.append(item)
        return out

    async def complete(
        self,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self._to_api_messages(messages),
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
        except asyncio.TimeoutError:
            raise LLMTimelimitError() from None
        except httpx.TimeoutException:
            raise LLMTimelimitError() from None
        except httpx.HTTPError as exc:
            raise LLMError(
                "LLM_API_ERROR", f"HTTP request failed: {exc}"
            ) from None

        if resp.status_code != 200:
            raise LLMError(
                "LLM_API_ERROR",
                f"HTTP {resp.status_code}: {resp.text[:500]}",
            )

        try:
            data = resp.json()
            choice = data["choices"][0]
            message = choice.get("message", {})
        except (ValueError, KeyError, IndexError) as exc:
            raise LLMInvalidResponseError(
                f"unexpected response shape: {resp.text[:300]}"
            ) from exc

        return LLMResponse(
            content=message.get("content"),
            tool_calls=message.get("tool_calls"),
            reasoning=message.get("reasoning_content")
            or message.get("reasoning"),
            usage=data.get("usage"),
        )