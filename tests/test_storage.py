from __future__ import annotations

import os
import tempfile

from telegram_devin_bridge.storage import Storage


def test_session_round_trip() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = Storage(os.path.join(tmp, "state.sqlite3"))
        assert store.get_session(1) is None
        store.set_session(1, "session-a")
        assert store.get_session(1) == "session-a"
        store.set_session(1, "session-b")
        assert store.get_session(1) == "session-b"
        store.clear_session(1)
        assert store.get_session(1) is None


def test_seen_events_idempotent() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = Storage(os.path.join(tmp, "state.sqlite3"))
        assert store.mark_seen("s1", "e1") is True
        assert store.mark_seen("s1", "e1") is False
        assert store.is_seen("s1", "e1") is True
        assert store.is_seen("s1", "missing") is False
