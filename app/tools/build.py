"""Assemble the default ToolRegistry with all built-in tools wired up."""

from __future__ import annotations

from pathlib import Path

from ..db.sqlite import Database
from .calculator import calculator_tool
from .executor import ToolExecutor
from .read_docs import _make_read_docs_tool
from .registry import ToolRegistry
from .search import MockSearchBackend, _make_search_tool
from .todo import _make_todo_tool


def _default_path(relative: str) -> Path:
    root = Path(__file__).resolve().parents[2]
    return root / relative


def build_registry(
    db: Database,
    docs_root: str | Path | None = None,
    search_data_path: str | Path | None = None,
    max_result_chars: int = 8000,
) -> ToolRegistry:
    registry = ToolRegistry()

    # calculator — pure, deterministic
    registry.register(calculator_tool)

    # search — mock backend
    if search_data_path is None:
        search_data_path = _default_path("data/search_mock.json")
    registry.register(_make_search_tool(MockSearchBackend(search_data_path)))

    # todo — stateful, scoped by user_id + session_id
    registry.register(_make_todo_tool(db))

    # read_docs — sandboxed filesystem access
    if docs_root is None:
        docs_root = _default_path("examples/docs")
    registry.register(_make_read_docs_tool(str(docs_root)))

    return registry


def build_executor(
    registry: ToolRegistry, max_result_chars: int = 8000
) -> ToolExecutor:
    return ToolExecutor(
        registry=registry,
        default_timeout=10.0,
        max_result_chars=max_result_chars,
    )