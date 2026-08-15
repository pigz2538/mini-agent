"""Scenario tests: user-level flows driven by FakeLLM.

These run the full AgentRuntime exactly the way the CLI would, but with a
scripted FakeLLM for determinism.
"""

import pytest

from app.session.events import FINAL_RESPONSE, TOOL_RESULT, USER_MESSAGE

from tests.conftest import make_runtime
from tests.helpers import FakeLLM, final_item, tool_item


@pytest.mark.asyncio
async def test_case1_direct_answer(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    llm = FakeLLM([final_item("你好，我是 MiniAgent，可以使用工具。")])
    resp = await runtime.run_turn(llm, "u1", session.id, "你好，介绍一下你自己")
    assert resp.finished
    types = [e.event_type for e in sessions.load_events(session.id)]
    assert TOOL_RESULT not in types
    assert FINAL_RESPONSE in types


@pytest.mark.asyncio
async def test_case2_calculator(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    llm = FakeLLM(
        [tool_item("calculator", {"expression": "37 * 24 + 11"}), final_item("899")]
    )
    resp = await runtime.run_turn(llm, "u1", session.id, "帮我计算 37 * 24 + 11")
    assert resp.text == "899"
    events = sessions.load_events(session.id)
    trs = [e for e in events if e.event_type == TOOL_RESULT]
    assert len(trs) == 1
    assert trs[0].payload["data"]["result"] == 899


@pytest.mark.asyncio
async def test_case3_search(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    llm = FakeLLM(
        [tool_item("search", {"query": "武汉天气"}), final_item("武汉今天阵雨。")]
    )
    resp = await runtime.run_turn(llm, "u1", session.id, "搜索武汉天气")
    assert "阵雨" in resp.text


@pytest.mark.asyncio
async def test_case4_todo_persistence(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    # turn 1: add a todo
    llm1 = FakeLLM([tool_item("todo", {"action": "add", "content": "周五提交周报"}), final_item("已添加")])
    await runtime.run_turn(llm1, "u1", session.id, "帮我记一个周五提交周报的待办")
    assert len(db.todo_list("u1", session.id)) == 1

    # turn 2: list todos
    llm2 = FakeLLM([tool_item("todo", {"action": "list"}), final_item("你的待办：周五提交周报")])
    resp2 = await runtime.run_turn(llm2, "u1", session.id, "我的待办有哪些？")
    assert "周五提交周报" in resp2.text


@pytest.mark.asyncio
async def test_case5_multi_tool(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    llm = FakeLLM(
        [
            tool_item("search", {"query": "武汉天气"}),
            tool_item("todo", {"action": "add", "content": "带伞"}),
            final_item("武汉有雨，已记录带伞待办。"),
        ]
    )
    resp = await runtime.run_turn(llm, "u1", session.id, "查武汉天气，有雨就记带伞")
    assert "带伞" in resp.text
    events = sessions.load_events(session.id)
    trs = [e for e in events if e.event_type == TOOL_RESULT]
    assert len(trs) == 2


@pytest.mark.asyncio
async def test_case6_tool_followup(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    llm1 = FakeLLM(
        [
            tool_item("search", {"query": "武汉天气"}),
            tool_item("search", {"query": "长沙天气"}),
            final_item("武汉阵雨，长沙晴。"),
        ]
    )
    await runtime.run_turn(llm1, "u1", session.id, "查武汉和长沙天气")
    # turn 2: model answers from prior context (no new search in script)
    llm2 = FakeLLM([final_item("武汉有雨，长沙晴，长沙更适合出门。")])
    resp2 = await runtime.run_turn(llm2, "u1", session.id, "哪个更适合出门？")
    assert "长沙" in resp2.text


@pytest.mark.asyncio
async def test_case7_session_isolation(db):
    runtime, sessions, _, _, _, _, session_a = make_runtime(db)
    session_b = sessions.create("u1", title="B")
    # session A: add todo '带伞'
    llm_a = FakeLLM([tool_item("todo", {"action": "add", "content": "带伞"}), final_item("ok")])
    await runtime.run_turn(llm_a, "u1", session_a.id, "添加带伞")
    # session B: add todo '写周报'
    llm_b = FakeLLM([tool_item("todo", {"action": "add", "content": "写周报"}), final_item("ok")])
    await runtime.run_turn(llm_b, "u1", session_b.id, "添加写周报")
    # verify isolation
    a = db.todo_list("u1", session_a.id)
    b = db.todo_list("u1", session_b.id)
    assert [t["content"] for t in a] == ["带伞"]
    assert [t["content"] for t in b] == ["写周报"]
    # histories are independent events
    ev_a = [e.event_type for e in sessions.load_events(session_a.id)]
    ev_b = [e.event_type for e in sessions.load_events(session_b.id)]
    assert set(ev_a) and set(ev_b)