"""Session event definitions (append-only event log)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

# Event types
USER_MESSAGE = "USER_MESSAGE"
LLM_RESPONSE = "LLM_RESPONSE"
LLM_TOOL_CALL = "LLM_TOOL_CALL"
TOOL_RESULT = "TOOL_RESULT"
FINAL_RESPONSE = "FINAL_RESPONSE"
SUMMARY_UPDATED = "SUMMARY_UPDATED"
STATE_UPDATED = "STATE_UPDATED"
ERROR = "ERROR"


@dataclass
class SessionEvent:
    session_id: str
    event_type: str
    payload: dict[str, Any]
    turn_id: str | None = None
    step_id: int = 0
    created_at: float = field(default_factory=time.time)

    def to_row(self) -> tuple:
        import json

        return (
            self.session_id,
            self.turn_id,
            self.step_id,
            self.event_type,
            json.dumps(self.payload, ensure_ascii=False, default=str),
            self.created_at,
        )

    @classmethod
    def from_row(cls, row: tuple) -> "SessionEvent":
        import json

        (
            _id,
            session_id,
            turn_id,
            step_id,
            event_type,
            payload_json,
            created_at,
        ) = row
        return cls(
            session_id=session_id,
            turn_id=turn_id,
            step_id=step_id,
            event_type=event_type,
            payload=json.loads(payload_json),
            created_at=created_at,
        )


def user_message_event(session_id: str, turn_id: str | None, content: str) -> SessionEvent:
    return SessionEvent(
        session_id=session_id,
        turn_id=turn_id,
        event_type=USER_MESSAGE,
        payload={"content": content},
    )


def llm_tool_call_event(
    session_id: str, turn_id: str | None, step_id: int, tool_calls: list[dict]
) -> SessionEvent:
    return SessionEvent(
        session_id=session_id,
        turn_id=turn_id,
        step_id=step_id,
        event_type=LLM_TOOL_CALL,
        payload={"tool_calls": tool_calls},
    )


def llm_response_event(
    session_id: str, turn_id: str | None, step_id: int, content: str | None
) -> SessionEvent:
    return SessionEvent(
        session_id=session_id,
        turn_id=turn_id,
        step_id=step_id,
        event_type=LLM_RESPONSE,
        payload={"content": content},
    )


def tool_result_event(
    session_id: str,
    turn_id: str | None,
    step_id: int,
    payload: dict[str, Any],
) -> SessionEvent:
    return SessionEvent(
        session_id=session_id,
        turn_id=turn_id,
        step_id=step_id,
        event_type=TOOL_RESULT,
        payload=payload,
    )


def final_response_event(session_id: str, turn_id: str | None, answer: str) -> SessionEvent:
    return SessionEvent(
        session_id=session_id,
        turn_id=turn_id,
        event_type=FINAL_RESPONSE,
        payload={"answer": answer},
    )


def summary_updated_event(session_id: str, turn_id: str | None, summary: str) -> SessionEvent:
    return SessionEvent(
        session_id=session_id,
        turn_id=turn_id,
        event_type=SUMMARY_UPDATED,
        payload={"summary": summary},
    )


def state_updated_event(session_id: str, turn_id: str | None, state: dict) -> SessionEvent:
    return SessionEvent(
        session_id=session_id,
        turn_id=turn_id,
        event_type=STATE_UPDATED,
        payload={"state": state},
    )


def error_event(session_id: str, turn_id: str | None, error: dict) -> SessionEvent:
    return SessionEvent(
        session_id=session_id,
        turn_id=turn_id,
        event_type=ERROR,
        payload={"error": error},
    )