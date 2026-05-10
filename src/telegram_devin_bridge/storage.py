"""SQLite-backed persistence for chat <-> session mappings and seen events.

The store is intentionally tiny: one chat (Telegram chat_id) maps to one
active Devin session. We also track which Devin event_ids we have already
forwarded so we never echo the same message twice.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from collections.abc import Iterable
from contextlib import contextmanager

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_sessions (
    chat_id INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS seen_events (
    session_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    PRIMARY KEY (session_id, event_id)
);

CREATE INDEX IF NOT EXISTS idx_seen_events_session ON seen_events(session_id);
"""


class Storage:
    """Thread-safe SQLite wrapper for the bridge's tiny state."""

    def __init__(self, path: str) -> None:
        self._path = path
        self._lock = threading.RLock()
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterable[sqlite3.Connection]:
        # SQLite connections are not safe to share across threads, so we
        # open a fresh connection per operation under a process-wide lock.
        with self._lock:
            conn = sqlite3.connect(self._path)
            try:
                conn.execute("PRAGMA journal_mode=WAL;")
                yield conn
                conn.commit()
            finally:
                conn.close()

    def get_session(self, chat_id: int) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT session_id FROM chat_sessions WHERE chat_id = ?",
                (chat_id,),
            ).fetchone()
        return row[0] if row else None

    def set_session(self, chat_id: int, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO chat_sessions (chat_id, session_id)
                VALUES (?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    session_id = excluded.session_id,
                    created_at = datetime('now')
                """,
                (chat_id, session_id),
            )

    def clear_session(self, chat_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM chat_sessions WHERE chat_id = ?", (chat_id,))

    def mark_seen(self, session_id: str, event_id: str) -> bool:
        """Mark an event as seen. Returns True if it was newly inserted."""
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO seen_events (session_id, event_id) VALUES (?, ?)",
                (session_id, event_id),
            )
            return cursor.rowcount > 0

    def is_seen(self, session_id: str, event_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM seen_events WHERE session_id = ? AND event_id = ?",
                (session_id, event_id),
            ).fetchone()
        return row is not None
