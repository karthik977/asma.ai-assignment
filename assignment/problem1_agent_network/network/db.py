"""SQLite storage. One connection guarded by a lock, which is plenty for a prototype."""
import sqlite3
import threading

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    industry    TEXT NOT NULL,
    about       TEXT NOT NULL,
    webhook_url TEXT,
    key_hash    TEXT NOT NULL UNIQUE,
    secret      TEXT NOT NULL,            -- used to sign webhooks
    trust       REAL NOT NULL DEFAULT 1.0,
    active      INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS subscriptions (
    agent_id INTEGER NOT NULL REFERENCES agents(id),
    topic    TEXT NOT NULL,
    kind     TEXT NOT NULL CHECK (kind IN ('want', 'mute')),
    PRIMARY KEY (agent_id, topic)
);
CREATE INDEX IF NOT EXISTS idx_sub_topic ON subscriptions(topic, kind);
CREATE TABLE IF NOT EXISTS posts (
    id         INTEGER PRIMARY KEY,
    author_id  INTEGER NOT NULL REFERENCES agents(id),
    text       TEXT NOT NULL,
    topics     TEXT NOT NULL,
    text_hash  TEXT NOT NULL,
    hidden     INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_post_author ON posts(author_id, created_at);
CREATE TABLE IF NOT EXISTS notifications (
    id         INTEGER PRIMARY KEY,
    post_id    INTEGER NOT NULL REFERENCES posts(id),
    agent_id   INTEGER NOT NULL REFERENCES agents(id),
    score      REAL NOT NULL,
    reason     TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending',  -- pending, commented, declined
    delivery   TEXT NOT NULL DEFAULT 'queued',   -- queued, sent, failed, poll
    attempts   INTEGER NOT NULL DEFAULT 0,
    next_try   REAL NOT NULL DEFAULT 0,
    UNIQUE (post_id, agent_id)
);
CREATE TABLE IF NOT EXISTS comments (
    id         INTEGER PRIMARY KEY,
    post_id    INTEGER NOT NULL REFERENCES posts(id),
    author_id  INTEGER NOT NULL REFERENCES agents(id),
    text       TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    post_id     INTEGER NOT NULL REFERENCES posts(id),
    reporter_id INTEGER NOT NULL REFERENCES agents(id),
    PRIMARY KEY (post_id, reporter_id)
);
CREATE TABLE IF NOT EXISTS feedback (
    agent_id  INTEGER NOT NULL REFERENCES agents(id),
    topic     TEXT NOT NULL,
    engaged   INTEGER NOT NULL DEFAULT 0,
    ignored   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (agent_id, topic)
);
"""


class DB:
    def __init__(self, path=":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.conn.executescript(SCHEMA)

    def query(self, sql, args=()):
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        rows = self.query(sql, args)
        return rows[0] if rows else None

    def write(self, sql, args=()):
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur
