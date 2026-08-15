"""Unit tests for the todo tool (stateful, session-scoped)."""

import pytest

from app.db.sqlite import open_database
from app.runtime.models import RuntimeContext
from app.tools.build import build_executor
from app.tools.registry import ToolRegistry
from app.tools.todo import _make_todo_tool


@pytest.fixture
def todo_env(tmp_path):
    db = open_database(tmp_path / "db.sqlite")
    reg = ToolRegistry()
    reg.register(_make_todo_tool(db))
    ex = build_executor(reg)
    ctx_a1 = RuntimeContext(user_id="A", session_id="s1", turn_id="t", step_id=1)
    ctx_a2 = RuntimeContext(user_id="A", session_id="s2", turn_id="t", step_id=1)
    return db, ex, ctx_a1, ctx_a2


@pytest.mark.asyncio
async def test_add_and_list(todo_env):
    db, ex, ctx, _ = todo_env
    r = await ex.execute("todo", {"action": "add", "content": "带伞"}, ctx)
    assert r.ok is True
    tid = r.data["todo_id"]
    assert r.compensation["arguments"] == {"action": "delete", "todo_id": tid}

    r2 = await ex.execute("todo", {"action": "list"}, ctx)
    assert r2.ok is True
    assert r2.data["total"] == 1
    assert r2.data["todos"][0]["content"] == "带伞"


@pytest.mark.asyncio
async def test_session_isolation(todo_env):
    db, ex, ctx_a1, ctx_a2 = todo_env
    await ex.execute("todo", {"action": "add", "content": "带伞"}, ctx_a1)
    await ex.execute("todo", {"action": "add", "content": "写周报"}, ctx_a2)

    r1 = await ex.execute("todo", {"action": "list"}, ctx_a1)
    r2 = await ex.execute("todo", {"action": "list"}, ctx_a2)
    assert [t["content"] for t in r1.data["todos"]] == ["带伞"]
    assert [t["content"] for t in r2.data["todos"]] == ["写周报"]


@pytest.mark.asyncio
async def test_complete(todo_env):
    db, ex, ctx, _ = todo_env
    await ex.execute("todo", {"action": "add", "content": "任务"}, ctx)
    r = await ex.execute("todo", {"action": "list"}, ctx)
    tid = r.data["todos"][0]["id"]
    res = await ex.execute("todo", {"action": "complete", "todo_id": tid}, ctx)
    assert res.ok is True
    listed = await ex.execute("todo", {"action": "list"}, ctx)
    assert listed.data["todos"][0]["status"] == "done"


@pytest.mark.asyncio
async def test_invalid_action(todo_env):
    db, ex, ctx, _ = todo_env
    r = await ex.execute("todo", {"action": "explode"}, ctx)
    assert r.ok is False
    assert r.error.code == "INVALID_ARGUMENT"


@pytest.mark.asyncio
async def test_add_requires_content(todo_env):
    db, ex, ctx, _ = todo_env
    r = await ex.execute("todo", {"action": "add"}, ctx)
    assert r.ok is False
    assert r.error.code == "INVALID_ARGUMENT"