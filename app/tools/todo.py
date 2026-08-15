"""Stateful todo tool, scoped by user_id + session_id."""

from __future__ import annotations

from typing import Any

from ..db.sqlite import Database
from ..runtime.models import ToolError
from .base import make_tool


def _make_todo_tool(db: Database):
    async def _todo_handler(
        action: str,
        content: str | None = None,
        todo_id: int | None = None,
        # injected by the executor via RuntimeContext
        _user_id: str | None = None,
        _session_id: str | None = None,
    ) -> dict:
        if _user_id is None or _session_id is None:
            raise ToolError(
                "TOOL_EXECUTION_ERROR",
                "todo tool requires a runtime context (user_id/session_id)",
            )

        action = (action or "").strip().lower()

        if action == "add":
            if not content:
                raise ToolError("INVALID_ARGUMENT", "content is required for add")
            todo_id = db.todo_add(_user_id, _session_id, content)
            return {
                "action": "add",
                "todo_id": todo_id,
                "content": content,
                "status": "pending",
                "compensation": {
                    "tool": "todo",
                    "arguments": {
                        "action": "delete",
                        "todo_id": todo_id,
                    },
                },
            }

        if action == "list":
            todos = db.todo_list(_user_id, _session_id)
            return {"action": "list", "todos": todos, "total": len(todos)}

        if action == "complete":
            if todo_id is None:
                raise ToolError("INVALID_ARGUMENT", "todo_id is required for complete")
            ok = db.todo_complete(_user_id, _session_id, todo_id)
            if not ok:
                raise ToolError("NOT_FOUND", f"todo {todo_id} not found in this session")
            return {"action": "complete", "todo_id": todo_id, "status": "done"}

        if action == "delete":
            if todo_id is None:
                raise ToolError("INVALID_ARGUMENT", "todo_id is required for delete")
            ok = db.todo_delete(_user_id, _session_id, todo_id)
            if not ok:
                raise ToolError("NOT_FOUND", f"todo {todo_id} not found in this session")
            return {"action": "delete", "todo_id": todo_id}

        raise ToolError(
            "INVALID_ARGUMENT", f"unknown todo action: {action}. Use add|list|complete|delete"
        )

    return make_tool(
        name="todo",
        description=(
            "Manage a persistent todo list for the current session. "
            "Actions: add (needs content), list, complete (needs todo_id), "
            "delete (needs todo_id)."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["add", "list", "complete", "delete"],
                },
                "content": {"type": "string", "description": "text of the todo (for add)"},
                "todo_id": {"type": "integer", "description": "todo id (for complete/delete)"},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
        handler=_todo_handler,
        timeout=3.0,
    )


todo_tool = _make_todo_tool  # bound in build_registry() with a db instance