"""Unit tests for the ToolExecutor: validation, timeout, exception normalization."""

import asyncio

import pytest

from app.runtime.models import RuntimeContext, ToolDefinition
from app.tools.executor import ToolExecutor
from app.tools.registry import ToolRegistry


def _reg(name, schema, handler, timeout=None):
    reg = ToolRegistry()
    reg.register(
        ToolDefinition(
            name=name,
            description="desc",
            parameters_schema=schema,
            handler=handler,
            timeout=timeout,
        )
    )
    return reg


def _ctx():
    return RuntimeContext(user_id="u", session_id="s", turn_id="t", step_id=1)


@pytest.mark.asyncio
async def test_invalid_argument_returns_error():
    schema = {
        "type": "object",
        "properties": {"x": {"type": "integer"}},
        "required": ["x"],
    }
    ex = ToolExecutor(_reg("t", schema, lambda **_: None))
    r = await ex.execute("t", {"x": "not-int"}, _ctx())
    assert r.ok is False
    assert r.error.code == "INVALID_ARGUMENT"


@pytest.mark.asyncio
async def test_tool_exception_normalized():
    def boom(**kwargs):
        raise RuntimeError("explosion")

    ex = ToolExecutor(_reg("t", {"type": "object", "properties": {}}, boom))
    r = await ex.execute("t", {}, _ctx())
    assert r.ok is False
    assert r.error.code == "TOOL_EXECUTION_ERROR"


@pytest.mark.asyncio
async def test_timeout():
    async def slow(**kwargs):
        await asyncio.sleep(5)

    ex = ToolExecutor(
        _reg("t", {"type": "object", "properties": {}}, slow, timeout=0.05)
    )
    r = await ex.execute("t", {}, _ctx())
    assert r.ok is False
    assert r.error.code == "TOOL_TIMEOUT"


@pytest.mark.asyncio
async def test_context_kwargs_injected():
    seen = {}

    async def handler(_user_id=None, _session_id=None, **kwargs):
        seen["user"] = _user_id
        seen["session"] = _session_id
        return {}

    ctx = RuntimeContext(user_id="alice", session_id="abc", turn_id="t", step_id=1)
    ex = ToolExecutor(_reg("t", {"type": "object", "properties": {}}, handler))
    r = await ex.execute("t", {}, ctx)
    assert r.ok is True
    assert seen == {"user": "alice", "session": "abc"}


@pytest.mark.asyncio
async def test_result_truncation():
    ex = ToolExecutor(
        _reg("t", {"type": "object", "properties": {}}, lambda **_: {"data": "x" * 5000}),
        max_result_chars=100,
    )
    r = await ex.execute("t", {}, _ctx())
    assert r.ok is True
    assert r.data["truncated"] is True


@pytest.mark.asyncio
async def test_compensation_removed_from_data():
    def handler(**kwargs):
        return {"action": "add", "compensation": {"tool": "x"}}

    ex = ToolExecutor(_reg("t", {"type": "object", "properties": {}}, handler))
    r = await ex.execute("t", {}, _ctx())
    assert r.ok is True
    assert "compensation" not in r.data
    assert r.compensation == {"tool": "x"}