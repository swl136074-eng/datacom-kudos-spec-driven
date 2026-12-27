PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name  TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'employee' CHECK (role IN ('employee', 'admin')),
    active        INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS kudos (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id            INTEGER NOT NULL REFERENCES users(id),
    recipient_id         INTEGER NOT NULL REFERENCES users(id),
    message              TEXT NOT NULL CHECK (length(trim(message)) BETWEEN 3 AND 500),
    is_visible           INTEGER NOT NULL DEFAULT 1 CHECK (is_visible IN (0, 1)),
    moderated_by         INTEGER REFERENCES users(id),
    moderated_at         TEXT,
    reason_for_moderation TEXT,
    deleted_at           TEXT,
    created_at           TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_kudos_feed ON kudos (is_visible, deleted_at, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_kudos_sender_time ON kudos (sender_id, created_at DESC);
