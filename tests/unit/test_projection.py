"""Unit tests for session projection and context building."""

from app.context.builder import ContextBuilder
from app.runtime.models import LLMMessage
from app.session.events import (
    FINAL_RESPONSE,
    LLM_TOOL_CALL,
    TOOL_RESULT,
    USER_MESSAGE,
    SessionEvent,
)
from app.session.projection import project_events_to_messages


def _ev(etype, payload, turn="t1", step=1):
    return SessionEvent(
        session_id="s", turn_id=turn, step_id=step,
        event_type=etype, payload=payload,
    )


def test_projection_basic():
    events = [
        _ev(USER_MESSAGE, {"content": "查天气"}),
        _ev(
            LLM_TOOL_CALL,
            {"tool_calls": [{"id": "c1", "name": "search", "arguments": {"query": "武汉"}}]},
        ),
        _ev(TOOL_RESULT, {"tool_call_id": "c1", "tool": "search", "ok": True, "data": {"total": 1}}),
        _ev(FINAL_RESPONSE, {"answer": "武汉有雨"}),
    ]
    msgs = project_events_to_messages(events, recent_turns=10)
    roles = [m.role for m in msgs]
    assert roles == ["user", "assistant", "tool", "assistant"]
    assert msgs[0].content == "查天气"
    assert msgs[3].content == "武汉有雨"


def test_projection_respects_recent_turns():
    events = []
    for i in range(30):
        events.append(_ev(USER_MESSAGE, {"content": f"m{i}"}, turn=f"t{i}"))
    msgs = project_events_to_messages(events, recent_turns=3)
    # only last 3 turns
    assert [m.content for m in msgs] == ["m27", "m28", "m29"]


def test_builder_produces_system_prefix():
    events = [_ev(USER_MESSAGE, {"content": "hi"}, turn="t1")]
    cb = ContextBuilder(recent_turns=8, compaction_trigger=12)
    msgs = cb.build_messages(None, events)
    assert msgs[0].role == "system"
    assert "MiniAgent" in msgs[0].content
    assert msgs[1].content == "hi"


def test_should_compact():
    cb = ContextBuilder(recent_turns=8, compaction_trigger=12)
    assert cb.should_compact(13) is True
    assert cb.should_compact(12) is False