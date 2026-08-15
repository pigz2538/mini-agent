"""Read_docs tool: read files inside a sandboxed docs directory."""

from __future__ import annotations

from .base import make_tool, resolve_sandbox_path

MAX_DOC_RESULT_CHARS = 6000


def _make_read_docs_tool(sandbox_root: str, max_chars: int = MAX_DOC_RESULT_CHARS):
    async def _read_docs_handler(path: str) -> dict:
        resolved = resolve_sandbox_path(path, sandbox_root)
        content = resolved.read_text(encoding="utf-8", errors="replace")
        truncated = len(content) > max_chars
        if truncated:
            content = content[:max_chars]
        return {"path": str(path), "content": content, "truncated": truncated}

    return make_tool(
        name="read_docs",
        description=(
            "Read a document from the example docs directory. The path is "
            "relative to the sandboxed docs root (e.g. 'company_policy.md')."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "relative doc path"}
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        handler=_read_docs_handler,
        timeout=5.0,
    )


read_docs_tool = _make_read_docs_tool  # bound in build_registry()