"""Tool Executor: validation, timeout, execution, and result normalization.

Execution chain:
    ToolDefinition
      -> validate arguments against JSON Schema
      -> inject RuntimeContext-derived kwargs (user_id/session_id)
      -> run handler under a timeout
      -> normalize exceptions and timeouts into ToolResult
"""

from __future__ import annotations

import asyncio
import inspect
import json
import time
from typing import Any

from jsonschema import ValidationError, validate

from ..runtime.models import RuntimeContext, ToolError, ToolResult
from .registry import ToolRegistry


def _inject_context_kwargs(
    handler: Any, args: dict[str, Any], context: RuntimeContext
) -> dict[str, Any]:
    """Inject reserved runtime kwargs if the handler accepts them."""
    try:
        sig = inspect.signature(handler)
    except (ValueError, TypeError):
        return args
    params = sig.parameters
    if "_user_id" in params:
        args = {**args, "_user_id": context.user_id}
    if "_session_id" in params:
        args = {**args, "_session_id": context.session_id}
    return args


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        default_timeout: float = 10.0,
        max_result_chars: int = 8000,
    ) -> None:
        self.registry = registry
        self.default_timeout = default_timeout
        self.max_result_chars = max_result_chars

    async def execute(
        self,
        name: str,
        arguments: dict[str, Any],
        context: RuntimeContext,
    ) -> ToolResult:
        tool = self.registry.require(name)
        start = time.monotonic()

        # 1. validate against schema
        try:
            validate(instance=arguments, schema=tool.parameters_schema)
        except ValidationError as exc:
            return self._fail(
                tool_call_id="",
                name=name,
                duration_ms=time.monotonic() - start,
                error=ToolError("INVALID_ARGUMENT", exc.message),
            )

        # 2. inject context kwargs
        kwargs = _inject_context_kwargs(tool.handler, dict(arguments), context)

        # 3. run under timeout
        timeout = tool.timeout or self.default_timeout
        try:
            result = await asyncio.wait_for(
                _call(tool.handler, kwargs), timeout=timeout
            )
        except asyncio.TimeoutError:
            return self._fail(
                tool_call_id="",
                name=name,
                duration_ms=time.monotonic() - start,
                error=ToolError("TOOL_TIMEOUT", f"tool '{name}' timed out"),
            )
        except ToolError as exc:
            return self._fail(
                tool_call_id="",
                name=name,
                duration_ms=time.monotonic() - start,
                error=exc,
            )
        except Exception as exc:  # noqa: BLE001
            return self._fail(
                tool_call_id="",
                name=name,
                duration_ms=time.monotonic() - start,
                error=ToolError(
                    "TOOL_EXECUTION_ERROR",
                    f"{type(exc).__name__}: {exc}",
                ),
            )

        # 4. normalize + truncate oversized results
        compensation = None
        if isinstance(result, dict):
            compensation = result.pop("compensation", None)
        result = self._truncate(result)

        return ToolResult(
            tool_call_id="",
            name=name,
            ok=True,
            data=result,
            duration_ms=time.monotonic() - start,
            compensation=compensation,
        )

    def _fail(
        self,
        tool_call_id: str,
        name: str,
        duration_ms: float,
        error: ToolError,
    ) -> ToolResult:
        return ToolResult(
            tool_call_id=tool_call_id,
            name=name,
            ok=False,
            error=error,
            duration_ms=duration_ms,
        )

    def _truncate(self, obj: Any) -> Any:
        if not self.max_result_chars:
            return obj
        try:
            s = json.dumps(obj, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            s = str(obj)
        if len(s) <= self.max_result_chars:
            return obj
        return {
            "truncated": True,
            "original_length": len(s),
            "content": s[: self.max_result_chars],
        }


async def _call(handler: Any, kwargs: dict[str, Any]) -> Any:
    if inspect.iscoroutinefunction(handler):
        return await handler(**kwargs)
    result = handler(**kwargs)
    if inspect.isawaitable(result):
        return await result
    return result