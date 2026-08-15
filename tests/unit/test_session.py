"""Unit tests for session manager and event persistence."""

from app.db.sqlite import open_database
from app.session.events import (
    FINAL_RESPONSE,
    USER_MESSAGE,
    user_message_event,
)
from app.session.manager import SessionManager


def test_create_and_get(tmp_path):
    db = open_database(tmp_path / "session.db")
    sm = SessionManager(db)
    rec = sm.create("userA")
    got = sm.get(rec.id)
    assert got is not None
    assert got.user_id == "userA"
    assert got.id == rec.id


def test_list_only_own_sessions(tmp_path):
    db = open_database(tmp_path / "session.db")
    sm = SessionManager(db)
    sm.create("A")
    sm.create("A")
    sm.create("B")
    a = sm.list_for_user("A")
    b = sm.list_for_user("B")
    assert len(a) == 2
    assert len(b) == 1


def test_event_roundtrip(tmp_path):
    db = open_database(tmp_path / "session.db")
    sm = SessionManager(db)
    rec = sm.create("userA")
    store = sm.store
    store.append(user_message_event(rec.id, "t1", "你好"))
    store.append(
        user_message_event(rec.id, "t2", "查天气")
    )
    events = store.load_events(rec.id)
    assert len(events) == 2
    assert events[0].event_type == USER_MESSAGE
    assert events[0].payload["content"] == "你好"


def test_summary_roundtrip(tmp_path):
    db = open_database(tmp_path / "session.db")
    sm = SessionManager(db)
    rec = sm.create("userA")
    sm.update_summary(rec.id, "a summary")
    got = sm.get(rec.id)
    assert got.summary == "a summary"