"""Session event store: persists events to SQLite and loads them back."""

from __future__ import annotations

from typing import Any

from ..db.sqlite import Database
from .events import SessionEvent, error_event


class SessionEventStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    # -- writes --
    def append(self, event: SessionEvent) -> None:
        self.db.append_event(event.session_id, event)

    def record_error(
        self, session_id: str, turn_id: str | None, error: dict[str, str]
    ) -> None:
        self.append(error_event(session_id, turn_id, error))

    # -- reads --
    def load_events(self, session_id: str) -> list[SessionEvent]:
        rows = self.db.list_events(session_id)
        return [_row_to_event(r) for r in rows]


def _row_to_event(row: dict[str, Any]) -> SessionEvent:
    import json

    return SessionEvent(
        session_id=row["session_id"],
        turn_id=row["turn_id"],
        step_id=row.get("step_id") or 0,
        event_type=row["event_type"],
        payload=json.loads(row["payload_json"] or "{}"),
        created_at=row["created_at"],
    )