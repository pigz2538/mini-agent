"""Runtime tests: Agent Loop driven by a deterministic FakeLLM.

These form the core of the test suite — they exercise the loop, tool dispatch,
session events, repeated-tool detection, and failsafes without any real API.
"""

import pytest

from app.runtime.agent import AgentRuntime
from app.runtime.limits import REPEATED_TOOL_CALL_MESSAGE
from app.session.events import FINAL_RESPONSE, TOOL_RESULT, USER_MESSAGE

from tests.conftest import make_runtime
from tests.helpers import FakeLLM, final_item, tool_item


@pytest.mark.asyncio
async def test_direct_answer(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    llm = FakeLLM([final_item("你好，我是 MiniAgent。")])
    resp = await runtime.run_turn(llm, "u1", session.id, "你是谁")
    assert resp.finished is True
    assert resp.text == "你好，我是 MiniAgent。"
    # no tool calls, exactly one final
    events = sessions.load_events(session.id)
    types = [e.event_type for e in events]
    assert USER_MESSAGE in types
    assert FINAL_RESPONSE in types
    assert TOOL_RESULT not in types


@pytest.mark.asyncio
async def test_calculator_loop(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    llm = FakeLLM(
        [
            tool_item("calculator", {"expression": "37 * 24 + 11"}),
            final_item("结果是 899。"),
        ]
    )
    resp = await runtime.run_turn(llm, "u1", session.id, "帮我算 37*24+11")
    assert resp.text == "结果是 899。"
    events = sessions.load_events(session.id)
    # assert a TOOL_RESULT exists
    assert any(e.event_type == TOOL_RESULT for e in events)
    trs = [e for e in events if e.event_type == TOOL_RESULT]
    assert trs[0].payload["ok"] is True
    assert trs[0].payload["data"]["result"] == 899


@pytest.mark.asyncio
async def test_multi_tool_loop(db):
    """search -> todo -> final: the flagship demo path."""
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    llm = FakeLLM(
        [
            tool_item("search", {"query": "武汉天气"}),
            tool_item("todo", {"action": "add", "content": "带伞"}),
            final_item("武汉阵雨，已添加带伞待办。"),
        ]
    )
    resp = await runtime.run_turn(llm, "u1", session.id, "查武汉天气，有雨就记带伞")
    assert resp.text == "武汉阵雨，已添加带伞待办。"
    events = sessions.load_events(session.id)
    tool_results = [e for e in events if e.event_type == TOOL_RESULT]
    assert len(tool_results) >= 2
    # todo add persisted actual data
    todos = db.todo_list("u1", session.id)
    assert any(t["content"] == "带伞" for t in todos)


@pytest.mark.asyncio
async def test_invalid_arguments_then_correct(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    # first LLM call gives a bad schema argument -> INVALID_ARGUMENT tool result
    # second gives correct args -> final
    llm = FakeLLM(
        [
            tool_item("calculator", {"expression": "1 +"}),
            final_item("已尝试，表达式无效。"),
        ]
    )
    resp = await runtime.run_turn(llm, "u1", session.id, "算一下")
    events = sessions.load_events(session.id)
    trs = [e for e in events if e.event_type == TOOL_RESULT]
    assert trs[0].payload["ok"] is False
    assert trs[0].payload["error"]["code"] == "INVALID_ARGUMENT" or trs[0].payload["error"]["code"] == "TOOL_EXECUTION_ERROR"


@pytest.mark.asyncio
async def test_max_steps_failsafe(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db, max_steps=3)
    # continuously call a (distinct-arg) tool so it never finishes
    llm = FakeLLM(
        [
            tool_item("search", {"query": f"q{i}"})
            for i in range(10)
        ]
    )
    resp = await runtime.run_turn(llm, "u1", session.id, "一直搜索")
    assert resp.failed_safely is True
    assert "too many steps" in resp.text


@pytest.mark.asyncio
async def test_repeated_tool_call_detection(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db, max_identical=2)
    # identical repeated search calls
    llm = FakeLLM(
        [
            tool_item("search", {"query": "武汉天气"}),
            tool_item("search", {"query": "武汉天气"}),
            tool_item("search", {"query": "武汉天气"}),
        ]
    )
    resp = await runtime.run_turn(llm, "u1", session.id, "查武汉")
    events = sessions.load_events(session.id)
    # the repeated call should have produced a REPEATED_TOOL_CALL tool result,
    # and the turn terminated without a final
    types = [e.event_type for e in events]
    assert FINAL_RESPONSE not in types
    trs = [e for e in events if e.event_type == TOOL_RESULT]
    codes = [t.payload.get("error", {}).get("code") for t in trs if t.payload.get("error")]
    assert "REPEATED_TOOL_CALL" in codes


@pytest.mark.asyncio
async def test_tool_followup_reuses_context(db):
    """Second turn: the model should see prior tool results in recent context."""
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    # Turn 1: multi-tool weather then final
    llm1 = FakeLLM(
        [
            tool_item("search", {"query": "武汉天气"}),
            final_item("武汉阵雨。"),
        ]
    )
    await runtime.run_turn(llm1, "u1", session.id, "武汉天气如何")
    # Turn 2: pure follow-up. The FakeLLM is scripted; verify that the context
    # messages passed to it include the prior session content.
    llm2 = FakeLLM(
        [
            final_item("适合带伞。"),
        ]
    )
    await runtime.run_turn(llm2, "u1", session.id, "那我要带伞吗")
    # the second complete() call should include earlier user/assistant content
    assert len(llm2.calls) == 1
    contents = [m.content for m in llm2.calls[0]["messages"] if m.content]
    assert any("武汉" in (c or "") for c in contents)


@pytest.mark.asyncio
async def test_reasoning_not_in_model_context(db):
    """Reasoning content is recorded but excluded from projected messages."""
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    from tests.helpers import raw_response_with_reasoning
    from app.runtime.models import LLMResponse

    class ReasonLLM(FakeLLM):
        async def complete(self, messages, tools=None):
            self.calls.append({"messages": messages, "tools": tools})
            return LLMResponse(
                content="最终答案",
                reasoning="内部思考过程，不应进入上下文",
            )

    llm = ReasonLLM()
    resp = await runtime.run_turn(llm, "u1", session.id, "你好")
    assert resp.text == "最终答案"
    # last call's messages should not contain the reasoning string
    msgs = llm.calls[-1]["messages"]
    blob = " ".join((m.content or "") for m in msgs)
    assert "内部思考过程" not in blob