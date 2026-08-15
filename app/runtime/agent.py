"""Agent Runtime: the orchestration loop connecting LLM, tools and session.

Owns:
    - LLM decision loop (RECEIVE -> BUILD_CONTEXT -> CALL_LLM -> PARSE ->
      VALIDATE -> EXECUTE -> STORE_OBSERVATION -> CHECK_LIMIT)
    - tool execution dispatch
    - repeated-tool-call detection
    - step limit / failsafe
    - session event persistence and compaction
    - tracing

The LLM only decides *what* to do; the Runtime decides *whether/how* to do it
and *how* it is saved.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid

from ..context.builder import ContextBuilder
from ..llm.base import LLMError
from ..runtime.models import RuntimeContext
from ..session.events import (
    FINAL_RESPONSE,
    LLM_RESPONSE,
    LLM_TOOL_CALL,
    SUMMARY_UPDATED,
    TOOL_RESULT,
    USER_MESSAGE,
    final_response_event,
    llm_response_event,
    llm_tool_call_event,
    summary_updated_event,
    tool_result_event,
    user_message_event,
)
from ..session.manager import SessionManager
from ..session.store import SessionEventStore
from ..tracing.tracer import Tracer
from ..tools.executor import ToolExecutor
from ..tools.registry import ToolRegistry
from .limits import (
    FAILSAFE_MESSAGE,
    MAX_IDENTICAL_TOOL_CALLS,
    MAX_STEPS,
    REPEATED_TOOL_CALL_MESSAGE,
)
from .models import (
    AgentResponse,
    LLMMessage,
    ToolError,
    ToolResult,
)
from .parser import DecisionParseError, parse_decision


class FailsafeTriggered(Exception):
    """Internal control-flow signal; not a system failure."""


class AgentRuntime:
    def __init__(
        self,
        session_manager: SessionManager,
        registry: ToolRegistry,
        executor: ToolExecutor,
        context_builder: ContextBuilder,
        tracing: Tracer,
        max_steps: int = MAX_STEPS,
        max_identical_tool_calls: int = MAX_IDENTICAL_TOOL_CALLS,
    ) -> None:
        self.sessions = session_manager
        self.event_store = self.sessions.store
        self.registry = registry
        self.executor = executor
        self.context_builder = context_builder
        self.tracing = tracing
        self.max_steps = max_steps
        self.max_identical_tool_calls = max_identical_tool_calls
        self._llm = None  # injected via complete()

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    async def run_turn(
        self,
        llm: object,
        user_id: str,
        session_id: str,
        user_input: str,
    ) -> AgentResponse:
        """Execute one full agent turn for a user message."""
        t0 = time.monotonic()
        session = self.sessions.get(session_id)
        if session is None:
            raise LookupError(f"session not found: {session_id}")

        turn_id = uuid.uuid4().hex
        self.tracing.start_turn(session_id, turn_id)

        # 1. RECEIVE_USER — persist user message
        self.event_store.append(
            user_message_event(session_id, turn_id, user_input)
        )
        self.sessions.touch(session_id, title=self._derive_title(user_input, session.title))

        # 2. Memory recall + compaction (start of every turn)
        all_events = self.event_store.load_events(session_id)
        summary = session.summary or ""
        total_turns = self._count_turns(all_events)
        if self.context_builder.should_compact(total_turns):
            summary = await self._compact(
                llm, session_id, turn_id, all_events, summary
            )
            session = self.sessions.get(session_id)

        # 3. plan the loop
        repeated_counts: dict[str, int] = {}

        for step in range(1, self.max_steps + 1):
            step_start = time.monotonic()

            # BUILD_CONTEXT + CALL_LLM
            events_now = self.event_store.load_events(session_id)
            messages = self.context_builder.build_messages(session, events_now)
            tool_schemas = self.registry.schemas()

            try:
                llm_response = await self._call_llm(llm, messages, tool_schemas)
            except LLMError as exc:
                self._record_error(session_id, turn_id, exc.code, exc.message)
                self.tracing.llm_step(
                    step, "ERROR", _ms(step_start), code=exc.code
                )
                return AgentResponse(
                    text=f"[{exc.code}] {exc.message}", turn_id=turn_id
                )
            except asyncio.TimeoutError:
                self._record_error(session_id, turn_id, "LLM_TIMEOUT", "llm timed out")
                self.tracing.llm_step(step, "TIMEOUT", _ms(step_start))
                return AgentResponse(
                    text="[LLM_TIMEOUT] the model request timed out", turn_id=turn_id
                )
            except DecisionParseError as exc:
                self._record_error(session_id, turn_id, "LLM_INVALID_RESPONSE", str(exc))
                self.tracing.llm_step(step, "INVALID_RESPONSE", _ms(step_start))
                return AgentResponse(
                    text=f"[LLM_INVALID_RESPONSE] {exc}", turn_id=turn_id
                )

            # PARSE_DECISION
            decision = parse_decision(llm_response)

            if decision.type == "final":
                self.tracing.llm_step(step, "FINAL", _ms(step_start))
                self.event_store.append(
                    final_response_event(session_id, turn_id, decision.answer or "")
                )
                self.sessions.touch(session_id)
                self._finish_trace()
                return AgentResponse(
                    text=decision.answer or "", turn_id=turn_id
                )

            # TOOL_CALL path
            self.tracing.llm_step(step, "TOOL_CALL", _ms(step_start))
            self.event_store.append(
                llm_tool_call_event(
                    session_id, turn_id, step, _tool_calls_to_payload(decision.tool_calls)
                )
            )
            # store (non-blocking) reasoning content only into the trace
            if decision.reasoning:
                self.tracing.records[-1]["reasoning"] = decision.reasoning

            # EXECUTE each tool call
            proceeded = False
            for tc in decision.tool_calls:
                fp = _fingerprint(tc.name, tc.arguments)
                repeated_counts[fp] = repeated_counts.get(fp, 0) + 1

                if repeated_counts[fp] > self.max_identical_tool_calls:
                    # exceeded allowed repeats -> failsafe terminate this turn
                    self._handle_repeated_tool(
                        session_id, turn_id, step, tc, error=True
                    )
                    return self._failsafe(turn_id)

                if repeated_counts[fp] == self.max_identical_tool_calls:
                    # warn instead of executing the identical call
                    self._handle_repeated_tool(
                        session_id, turn_id, step, tc, error=False
                    )
                    proceeded = True
                    continue

                # normal execution
                result = await self.executor.execute(
                    tc.name, tc.arguments, self._context(session_id, turn_id, step)
                )
                self._store_tool_result(
                    session_id, turn_id, step, tc, result, step_start
                )
                proceeded = True

            if not proceeded:
                # just in case: no tool executed -> break to avoid infinite loop
                break

        # MAX_STEPS exceeded -> failsafe
        return self._failsafe(turn_id)

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    async def _call_llm(self, llm, messages, tool_schemas):
        return await llm.complete(messages=messages, tools=tool_schemas)

    def _context(self, session_id: str, turn_id: str, step: int) -> RuntimeContext:
        return RuntimeContext(
            user_id=self._current_user_id(session_id),
            session_id=session_id,
            turn_id=turn_id,
            step_id=step,
        )

    def _current_user_id(self, session_id: str) -> str:
        s = self.sessions.get(session_id)
        return s.user_id if s else ""

    def _store_tool_result(
        self,
        session_id: str,
        turn_id: str,
        step: int,
        tc,
        result: ToolResult,
        step_start: float,
    ) -> None:
        result.tool_call_id = tc.id
        payload = {
            "tool_call_id": tc.id,
            "tool": tc.name,
            "ok": result.ok,
            "data": result.data,
            "error": result.error.to_dict() if result.error else None,
            "duration_ms": result.duration_ms,
            "compensation": result.compensation,
        }
        self.event_store.append(
            tool_result_event(session_id, turn_id, step, payload)
        )
        status = "SUCCESS" if result.ok else "ERROR"
        self.tracing.tool_step(
            step,
            tc.name,
            status,
            result.duration_ms,
            arguments=tc.arguments,
            result=result.data if result.ok else result.error.to_dict()
            if result.error else None,
        )

    def _handle_repeated_tool(
        self, session_id, turn_id, step, tc, error: bool
    ) -> None:
        err = ToolError(
            "REPEATED_TOOL_CALL",
            REPEATED_TOOL_CALL_MESSAGE if not error else "repeated tool call, stopping turn",
        )
        payload = {
            "tool_call_id": tc.id,
            "tool": tc.name,
            "ok": False,
            "data": None,
            "error": err.to_dict(),
            "duration_ms": 0.0,
            "compensation": None,
        }
        self.event_store.append(
            tool_result_event(session_id, turn_id, step, payload)
        )
        self.tracing.tool_step(
            step, tc.name, "REPEATED", 0.0, arguments=tc.arguments
        )

    async def _compact(self, llm, session_id, turn_id, all_events, old_summary):
        """Roll the oldest turns into the summary, keeping recent ones as-is."""
        from ..context.compactor import compact_with_llm

        # group by turn
        turn_map: dict[str, list] = {}
        order: list[str] = []
        for ev in all_events:
            key = ev.turn_id or "pre"
            if key not in turn_map:
                turn_map[key] = []
                order.append(key)
            turn_map[key].append(ev)

        keep = order[-self.context_builder.recent_turns :]
        keep_set = set(keep)
        old_events = [e for k in order if k not in keep_set for e in turn_map[k]]

        history_messages = self._render_history_messages(old_events)
        new_summary = await compact_with_llm(
            llm, old_summary, history_messages
        )
        self.event_store.append(
            summary_updated_event(session_id, turn_id, new_summary)
        )
        self.sessions.update_summary(session_id, new_summary)
        return new_summary

    def _render_history_messages(self, events):
        # produce a compact textual history for the summarizer (avoid round-trip)
        msgs: list[LLMMessage] = []
        for ev in events:
            if ev.event_type == USER_MESSAGE:
                msgs.append(LLMMessage(role="user", content=ev.payload.get("content")))
            elif ev.event_type == FINAL_RESPONSE:
                msgs.append(LLMMessage(role="assistant", content=ev.payload.get("answer")))
        return msgs

    def _record_error(self, session_id, turn_id, code, message) -> None:
        from ..session.events import error_event

        self.event_store.append(
            error_event(session_id, turn_id, {"code": code, "message": message})
        )

    def _failsafe(self, turn_id: str) -> AgentResponse:
        self._finish_trace()
        return AgentResponse(
            text=FAILSAFE_MESSAGE, turn_id=turn_id, failed_safely=True
        )

    def _finish_trace(self) -> None:
        self.tracing.done()

    @staticmethod
    def _count_turns(events) -> int:
        return len({e.turn_id for e in events if e.turn_id})

    @staticmethod
    def _derive_title(user_input: str, current: str) -> str | None:
        if current and not current.startswith("session-"):
            return None
        snippet = user_input.strip().replace("\n", " ")[:40]
        return snippet if snippet else None


def _fingerprint(name: str, arguments: dict) -> str:
    try:
        args = json.dumps(arguments, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError):
        args = str(arguments)
    return f"{name}|{args}"


def _tool_calls_to_payload(tool_calls) -> list[dict]:
    return [
        {
            "id": tc.id,
            "name": tc.name,
            "arguments": tc.arguments,
        }
        for tc in tool_calls
    ]


def _ms(monotonic_start: float) -> float:
    return (time.monotonic() - monotonic_start) * 1000.0