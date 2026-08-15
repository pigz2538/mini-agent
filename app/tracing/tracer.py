"""Tracer: records every step of an agent turn for observability."""

from __future__ import annotations

import time
import uuid
from typing import Any


class Tracer:
    def __init__(self, store_trace: bool = True) -> None:
        self.store_trace = store_trace
        self.records: list[dict[str, Any]] = []
        self._events: list[dict[str, Any]] = []

    # -- turn lifecycle --
    def start_turn(
        self, session_id: str, turn_id: str | None = None
    ) -> str:
        tid = turn_id or uuid.uuid4().hex
        self.trace_id = uuid.uuid4().hex
        self.session_id = session_id
        self.turn_id = tid
        self.records = []
        return tid

    def step(
        self,
        step: int,
        type_: str,
        status: str,
        duration_ms: float,
        **extra: Any,
    ) -> None:
        record: dict[str, Any] = {
            "trace_id": getattr(self, "trace_id", None),
            "session_id": getattr(self, "session_id", None),
            "turn_id": getattr(self, "turn_id", None),
            "step": step,
            "type": type_,
            "status": status,
            "duration_ms": round(duration_ms, 3),
        }
        record.update(extra)
        self.records.append(record)

    def llm_step(self, step: int, decision: str, duration_ms: float, **extra) -> None:
        self.step(step, "llm", decision, duration_ms, **extra)

    def tool_step(
        self,
        step: int,
        tool: str,
        status: str,
        duration_ms: float,
        arguments: dict | None = None,
        result: Any = None,
    ) -> None:
        rec_extra: dict[str, Any] = {"tool": tool}
        if arguments is not None:
            rec_extra["arguments"] = arguments
        if result is not None:
            rec_extra["result"] = result
        self.step(step, "tool", status, duration_ms, **rec_extra)

    def done(self) -> list[dict[str, Any]]:
        return self.records


# convenience async timing helper
class _Timer:
    def __init__(self) -> None:
        self.start: float = time.monotonic()

    def ms(self) -> float:
        return (time.monotonic() - self.start) * 1000.0


def timer() -> _Timer:
    return _Timer()