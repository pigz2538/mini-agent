"""Session manager: create / list / switch sessions, load event logs."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from ..db.sqlite import Database
from ..runtime.models import SessionRecord
from .store import SessionEventStore


class SessionManager:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.store = SessionEventStore(db)

    def _utcnow(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def create(self, user_id: str, title: str = "") -> SessionRecord:
        session_id = uuid.uuid4().hex
        now = self._utcnow()
        if not title:
            title = f"session-{session_id[:8]}"
        self.db.create_session(session_id, user_id, title)
        return SessionRecord(
            id=session_id,
            user_id=user_id,
            title=title,
            summary="",
            status="active",
            created_at=now,
            updated_at=now,
        )

    def get(self, session_id: str) -> SessionRecord | None:
        row = self.db.get_session(session_id)
        if not row:
            return None
        return SessionRecord(
            id=row["id"],
            user_id=row["user_id"],
            title=row["title"] or "",
            summary=row["summary"] or "",
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def touch(self, session_id: str, title: str | None = None) -> None:
        self.db.touch_session(session_id, title=title)

    def list_for_user(self, user_id: str) -> list[SessionRecord]:
        rows = self.db.list_sessions(user_id)
        return [
            SessionRecord(
                id=r["id"],
                user_id=r["user_id"],
                title=r["title"] or "",
                summary=r["summary"] or "",
                status=r["status"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
            for r in rows
        ]

    def update_summary(self, session_id: str, summary: str) -> None:
        self.db.update_session_summary(session_id, summary)

    def load_events(self, session_id: str):
        return self.store.load_events(session_id)