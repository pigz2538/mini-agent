-- MiniAgent Runtime schema

CREATE TABLE IF NOT EXISTS sessions (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    title       TEXT,
    summary     TEXT,
    status      TEXT DEFAULT 'active',
    created_at  REAL,
    updated_at  REAL
);

CREATE TABLE IF NOT EXISTS session_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    turn_id     TEXT,
    step_id     INTEGER DEFAULT 0,
    event_type  TEXT NOT NULL,
    payload_json TEXT,
    created_at  REAL
);

CREATE INDEX IF NOT EXISTS idx_events_session_created
    ON session_events (session_id, created_at);

CREATE TABLE IF NOT EXISTS todos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL,
    session_id  TEXT NOT NULL,
    content     TEXT NOT NULL,
    status      TEXT DEFAULT 'pending',
    created_at  REAL,
    updated_at  REAL
);

CREATE INDEX IF NOT EXISTS idx_todos_user_session_status
    ON todos (user_id, session_id, status);