"""Tool base helpers and the search/doc sandbox resolution."""

from __future__ import annotations

import os
from pathlib import Path

from ..runtime.models import ToolDefinition, ToolError


def resolve_sandbox_path(
    requested: str, sandbox_root: str | Path
) -> Path:
    """Resolve a requested relative path and verify it stays inside `sandbox_root`.

    Blocks path traversal such as ``../etc/passwd``.
    """
    root = Path(sandbox_root).resolve()
    candidate = (root / requested).resolve()
    if not candidate.is_relative_to(root):
        raise ToolError(
            "INVALID_ARGUMENT",
            f"path escapes the sandbox root: {requested}",
        )
    if not candidate.exists():
        raise ToolError("INVALID_ARGUMENT", f"file not found: {requested}")
    return candidate


def make_tool(
    name: str,
    description: str,
    parameters_schema: dict,
    handler,
    timeout: float | None = None,
) -> ToolDefinition:
    return ToolDefinition(
        name=name,
        description=description,
        parameters_schema=parameters_schema,
        handler=handler,
        timeout=timeout,
    )