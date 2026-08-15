"""Unit tests for the mock search tool."""

import json
from pathlib import Path

import pytest

from app.runtime.models import RuntimeContext
from app.tools.build import build_executor
from app.tools.registry import ToolRegistry
from app.tools.search import MockSearchBackend, _make_search_tool


@pytest.fixture
def search_tool():
    # point at a temp data file
    return _make_search_tool(MockSearchBackend(_sample_data()))


def _sample_data() -> Path:
    import tempfile

    data = {
        "武汉天气": {"title": "武汉天气", "snippet": "武汉今天阵雨。"},
        "长沙天气": {"title": "长沙天气", "snippet": "长沙今天晴。"},
    }
    p = Path(tempfile.gettempdir()) / "search_mock_test.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def build_registry_with_search(search_tool):
    reg = ToolRegistry()
    reg.register(search_tool)
    return reg


@pytest.mark.asyncio
async def test_search_finds_hit(search_tool):
    reg = build_registry_with_search(search_tool)
    ex = build_executor(reg)
    ctx = RuntimeContext(user_id="u", session_id="s", turn_id="t", step_id=1)
    r = await ex.execute("search", {"query": "武汉天气"}, ctx)
    assert r.ok is True
    assert r.data["total"] > 0
    assert any("武汉" in c["snippet"] for c in r.data["results"])


@pytest.mark.asyncio
async def test_search_no_hit(search_tool):
    reg = build_registry_with_search(search_tool)
    ex = build_executor(reg)
    ctx = RuntimeContext(user_id="u", session_id="s", turn_id="t", step_id=1)
    r = await ex.execute("search", {"query": "不存在的关键词xyz123"}, ctx)
    assert r.ok is True
    assert r.data["total"] == 0


@pytest.mark.asyncio
async def test_search_requires_query(search_tool):
    reg = build_registry_with_search(search_tool)
    ex = build_executor(reg)
    ctx = RuntimeContext(user_id="u", session_id="s", turn_id="t", step_id=1)
    r = await ex.execute("search", {}, ctx)
    assert r.ok is False
    assert r.error.code == "INVALID_ARGUMENT"