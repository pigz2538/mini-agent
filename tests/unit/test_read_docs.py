"""Unit tests for read_docs (sandboxed file access)."""

import pytest

from app.runtime.models import RuntimeContext, ToolError
from app.tools.base import resolve_sandbox_path
from app.tools.build import build_executor
from app.tools.read_docs import _make_read_docs_tool
from app.tools.registry import ToolRegistry


@pytest.fixture
def docs_env(tmp_path):
    sandbox = tmp_path / "docs"
    sandbox.mkdir()
    (sandbox / "policy.md").write_text("工作政策", encoding="utf-8")
    reg = ToolRegistry()
    reg.register(_make_read_docs_tool(str(sandbox)))
    ex = build_executor(reg)
    ctx = RuntimeContext(user_id="u", session_id="s", turn_id="t", step_id=1)
    return sandbox, ex, ctx


@pytest.mark.asyncio
async def test_read_within_sandbox(docs_env):
    sandbox, ex, ctx = docs_env
    r = await ex.execute("read_docs", {"path": "policy.md"}, ctx)
    assert r.ok is True
    assert r.data["content"] == "工作政策"
    assert r.data["truncated"] is False


@pytest.mark.asyncio
async def test_path_traversal_blocked(docs_env):
    sandbox, ex, ctx = docs_env
    r = await ex.execute("read_docs", {"path": "../../etc/passwd"}, ctx)
    assert r.ok is False
    assert r.error.code == "INVALID_ARGUMENT"


def test_resolve_blocks_traversal(tmp_path):
    root = tmp_path / "docs"
    root.mkdir()
    with pytest.raises(ToolError):
        resolve_sandbox_path("../../etc/passwd", root)
    with pytest.raises(ToolError):
        resolve_sandbox_path("nope/missing.txt", root)


@pytest.mark.asyncio
async def test_missing_file(docs_env):
    sandbox, ex, ctx = docs_env
    r = await ex.execute("read_docs", {"path": "missing.txt"}, ctx)
    assert r.ok is False
    assert r.error.code == "INVALID_ARGUMENT"


@pytest.mark.asyncio
async def test_truncation(tmp_path):
    sandbox = tmp_path / "docs"
    sandbox.mkdir()
    (sandbox / "big.md").write_text("x" * 10000, encoding="utf-8")
    reg = ToolRegistry()
    reg.register(_make_read_docs_tool(str(sandbox), max_chars=100))
    ex = build_executor(reg)
    ctx = RuntimeContext(user_id="u", session_id="s", turn_id="t", step_id=1)
    r = await ex.execute("read_docs", {"path": "big.md"}, ctx)
    assert r.ok is True
    assert r.data["truncated"] is True
    assert len(r.data["content"]) <= 200