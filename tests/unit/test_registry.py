"""Unit tests for the ToolRegistry."""

import pytest

from app.runtime.models import ToolDefinition, ToolError
from app.tools.calculator import calculator_tool
from app.tools.registry import ToolRegistry


@pytest.fixture
def registry():
    return ToolRegistry()


def test_register_and_get(registry):
    registry.register(calculator_tool)
    tool = registry.get("calculator")
    assert tool is not None
    assert tool.name == "calculator"


def test_unregister(registry):
    registry.register(calculator_tool)
    registry.unregister("calculator")
    assert registry.get("calculator") is None


def test_require_raises_on_missing(registry):
    with pytest.raises(ToolError) as exc:
        registry.require("nope")
    assert exc.value.code == "TOOL_NOT_FOUND"


def test_list_and_schemas(registry):
    registry.register(calculator_tool)
    assert [t.name for t in registry.list()] == ["calculator"]
    schemas = registry.schemas()
    assert schemas[0]["type"] == "function"
    assert schemas[0]["function"]["name"] == "calculator"
    assert "parameters" in schemas[0]["function"]


def test_duplicate_overwrites(registry):
    other = ToolDefinition(
        name="calculator",
        description="other",
        parameters_schema={"type": "object"},
        handler=lambda **_: None,
    )
    registry.register(other)
    assert registry.get("calculator").description == "other"