"""Unit tests for the calculator tool."""

import pytest

from app.tools.calculator import _safe_eval, calculator_tool


async def call(name, arguments, context=None):
    from app.runtime.models import RuntimeContext

    from app.tools.build import build_executor
    from app.tools.registry import ToolRegistry

    reg = ToolRegistry()
    reg.register(calculator_tool)
    ex = build_executor(reg)
    ctx = context or RuntimeContext(
        user_id="u", session_id="s", turn_id="t", step_id=1
    )
    return await ex.execute(name, arguments, ctx)


@pytest.mark.asyncio
async def test_basic_multiply():
    r = await call("calculator", {"expression": "23 * 17"})
    assert r.ok is True
    assert r.data["result"] == 391


@pytest.mark.asyncio
async def test_add_sub_parens():
    r = await call("calculator", {"expression": "37 * 24 + 11"})
    assert r.ok is True
    assert r.data["result"] == 899


@pytest.mark.asyncio
async def test_division_and_floor():
    assert (await call("calculator", {"expression": "10 / 4"})).data["result"] == 2.5
    assert (await call("calculator", {"expression": "10 // 3"})).data["result"] == 3
    assert (await call("calculator", {"expression": "10 % 3"})).data["result"] == 1


@pytest.mark.asyncio
async def test_schema_rejects_missing_expression():
    r = await call("calculator", {})
    assert r.ok is False
    assert r.error is not None
    assert r.error.code == "INVALID_ARGUMENT"


@pytest.mark.asyncio
async def test_invalid_expression():
    r = await call("calculator", {"expression": "1 +"})
    assert r.ok is False
    assert r.error.code == "TOOL_EXECUTION_ERROR"


@pytest.mark.asyncio
async def test_no_exec_allowed():
    with pytest.raises(Exception):
        _safe_eval("__import__('os').system('echo hi')")
    # unknown attributes are rejected at node-walk / evaluation
    r = await call("calculator", {"expression": "(__import__('os'))"})
    assert r.ok is False


@pytest.mark.asyncio
async def test_schema_has_required():
    assert "expression" in calculator_tool.parameters_schema["required"]
    assert calculator_tool.parameters_schema["properties"]["expression"]["type"] == "string"