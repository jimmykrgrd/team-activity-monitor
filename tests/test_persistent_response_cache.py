"""SQLite response cache survives new store instances (restart simulation)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from team_activity_monitor.response_cache_store import PersistentResponseCache


def test_cache_survives_new_instance():
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "cache.db"
        store1 = PersistentResponseCache(db, ttl_seconds=3600, max_entries=50)
        store1.set("show merged prs", 200, {"answer": "hello", "routing": "direct_reply"})

        store2 = PersistentResponseCache(db, ttl_seconds=3600, max_entries=50)
        hit = store2.get("show merged prs")
        assert hit is not None
        status, body = hit
        assert status == 200
        assert body["answer"] == "hello"


def test_cache_respects_ttl():
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "cache.db"
        store = PersistentResponseCache(db, ttl_seconds=1, max_entries=10)
        store.set("q", 200, {"answer": "x"})
        assert store.get("q") is not None
        import time

        time.sleep(1.1)
        store._prune_expired()
        assert store.get("q") is None


def test_cache_max_entries_evicts_oldest():
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "cache.db"
        store = PersistentResponseCache(db, ttl_seconds=3600, max_entries=2)
        store.set("a", 200, {"answer": "1"})
        store.set("b", 200, {"answer": "2"})
        store.get("a")
        store.set("c", 200, {"answer": "3"})
        assert store.get("a") is not None
        assert store.get("b") is None
        assert store.get("c") is not None
