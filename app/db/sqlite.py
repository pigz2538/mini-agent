"""SQLite storage layer.

Provides a thin, synchronous wrapper over SQLite used by the session store,
the todo tool, and the session manager.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from ..runtime.models import ToolError

_INIT_LOCK = threading.Lock()


class Database:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        self._local = threading.local()

    # -- connection management (one per thread, for async safety) --
    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            self._local.conn = conn
        return conn

    def init_schema(self) -> None:
        path = Path(__file__).parent / "schema.sql"
        with _INIT_LOCK:
            with self._conn() as conn:
                conn.executescript(path.read_text(encoding="utf-8"))

    # -- sessions --
    def create_session(
        self,
        session_id: str,
        user_id: str,
        title: str = "",
    ) -> None:
        now = time.time()
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO sessions (id, user_id, title, status, created_at, updated_at) "
                "VALUES (?, ?, ?, 'active', ?, ?)",
                (session_id, user_id, title, now, now),
            )

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        row = self._conn().execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        return dict(row) if row else None

    def list_sessions(self, user_id: str) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM sessions WHERE user_id = ? ORDER BY updated_at DESC",
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def touch_session(self, session_id: str, title: str | None = None) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE sessions SET updated_at = ?, "
                "title = COALESCE(?, title) WHERE id = ?",
                (time.time(), title, session_id),
            )

    def update_session_summary(self, session_id: str, summary: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE sessions SET summary = ?, updated_at = ? "
                "WHERE id = ?",
                (summary, time.time(), session_id),
            )

    # -- session events --
    def append_event(self, session_id: str, event: Any) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO session_events "
                "(session_id, turn_id, step_id, event_type, payload_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                event.to_row(),
            )

    def list_events(self, session_id: str) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM session_events WHERE session_id = ? "
            "ORDER BY created_at ASC, id ASC",
            (session_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    # -- todos --
    def todo_add(
        self, user_id: str, session_id: str, content: str
    ) -> int:
        now = time.time()
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO todos (user_id, session_id, content, status, created_at, updated_at) "
                "VALUES (?, ?, ?, 'pending', ?, ?)",
                (user_id, session_id, content, now, now),
            )
            return int(cur.lastrowid)

    def todo_list(
        self, user_id: str, session_id: str
    ) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM todos WHERE user_id = ? AND session_id = ? "
            "ORDER BY created_at ASC",
            (user_id, session_id),
        ).fetchall()
        return [dict(r) for r in rows]

    def todo_complete(self, user_id: str, session_id: str, todo_id: int) -> bool:
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE todos SET status = 'done', updated_at = ? "
                "WHERE id = ? AND user_id = ? AND session_id = ?",
                (time.time(), todo_id, user_id, session_id),
            )
            return cur.rowcount > 0

    def todo_delete(self, user_id: str, session_id: str, todo_id: int) -> bool:
        with self._conn() as conn:
            cur = conn.execute(
                "DELETE FROM todos WHERE id = ? AND user_id = ? AND session_id = ?",
                (todo_id, user_id, session_id),
            )
            return cur.rowcount > 0


def open_database(db_path: str | Path) -> Database:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = Database(path)
    db.init_schema()
    return db