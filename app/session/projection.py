"""Session projection: convert the append-only event log into LLM messages.

Only model-relevant information is projected. Trace timestamps, durations,
error stacks, raw reasoning, and DB metadata never enter the model context.
"""

from __future__ import annotations

from typing import Any

from ..runtime.models import LLMMessage
from .events import (
    FINAL_RESPONSE,
    LLM_RESPONSE,
    LLM_TOOL_CALL,
    TOOL_RESULT,
    USER_MESSAGE,
)
from .events import SessionEvent


def project_events_to_messages(
    events: list[SessionEvent],
    recent_turns: int,
) -> list[LLMMessage]:
    """Project events into `role` messages for the LLM.

    Recent history is kept as full messages. Older turns are excluded here;
    the ContextBuilder prepends the session summary for those.
    """
    # Group events into turns first.
    turns: dict[Any, list[SessionEvent]] = {}
    for ev in events:
        key = ev.turn_id or "pre"
        turns.setdefault(key, []).append(ev)

    ordered: list[tuple[Any, list[SessionEvent]]] = []
    for ev in events:
        key = ev.turn_id or "pre"
        if key not in [k for k, _ in ordered]:
            ordered.append((key, turns[key]))

    selected = ordered[-recent_turns:]
    messages: list[LLMMessage] = []
    for _, turn_events in selected:
        messages.extend(_project_turn(turn_events))
    return messages


def _project_turn(events: list[SessionEvent]) -> list[LLMMessage]:
    msgs: list[LLMMessage] = []
    for ev in events:
        etype = ev.event_type
        p = ev.payload

        if etype == USER_MESSAGE:
            msgs.append(LLMMessage(role="user", content=p.get("content")))
        elif etype == LLM_TOOL_CALL:
            for tc in p.get("tool_calls", []):
                msgs.append(
                    LLMMessage(
                        role="assistant",
                        content=None,
                        tool_calls=[
                            {
                                "id": tc.get("id", ""),
                                "type": "function",
                                "function": {
                                    "name": tc.get("name", ""),
                                    "arguments": _args_str(
                                        tc.get("arguments", {})
                                    ),
                                },
                            }
                        ],
                    )
                )
        elif etype == TOOL_RESULT:
            msgs.append(
                LLMMessage(
                    role="tool",
                    tool_call_id=p.get("tool_call_id", ""),
                    content=_tool_result_content(p),
                )
            )
        elif etype == LLM_RESPONSE:
            content = p.get("content")
            if content:
                msgs.append(LLMMessage(role="assistant", content=content))
        elif etype == FINAL_RESPONSE:
            answer = p.get("answer")
            if answer:
                msgs.append(LLMMessage(role="assistant", content=answer))
    return msgs


def _args_str(arguments: Any) -> str:
    import json

    if isinstance(arguments, str):
        return arguments
    try:
        return json.dumps(arguments, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(arguments)


def _tool_result_content(p: dict[str, Any]) -> str:
    if p.get("ok") is True:
        return f"[tool {p.get('tool','')}] {_j(p.get('data'))}"
    return (
        f"[tool {p.get('tool','')}] failed: "
        f"{p.get('error', {}).get('code', 'ERROR')} {_j(p.get('error', {}))}"
    )


def _j(obj: Any) -> str:
    import json

    try:
        return json.dumps(obj, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(obj)