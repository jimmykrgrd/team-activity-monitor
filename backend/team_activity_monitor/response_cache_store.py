"""SQLite-backed /api/ask response cache (survives process restarts)."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class PersistentResponseCache:
    """LRU + TTL cache keyed by normalized question text."""

    def __init__(
        self,
        db_path: Path | None = None,
        *,
        ttl_seconds: int,
        max_entries: int,
    ) -> None:
        self._ttl_seconds = max(0, int(ttl_seconds))
        self._max_entries = max(0, int(max_entries))
        self._enabled = self._ttl_seconds > 0 and self._max_entries > 0
        self._lock = threading.Lock()
        self._db_path = db_path or (_DATA_DIR / "response_cache.db")
        if self._enabled:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_db()
            self._prune_expired()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS response_cache (
                    cache_key TEXT PRIMARY KEY,
                    status INTEGER NOT NULL,
                    body_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    accessed_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_response_cache_accessed ON response_cache(accessed_at)"
            )
            conn.commit()

    def _prune_expired(self) -> None:
        if not self._enabled:
            return
        cutoff = time.time() - self._ttl_seconds
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM response_cache WHERE accessed_at < ?", (cutoff,))
            conn.commit()

    def _enforce_max_entries(self, conn: sqlite3.Connection) -> None:
        row = conn.execute("SELECT COUNT(*) AS n FROM response_cache").fetchone()
        excess = int(row["n"]) - self._max_entries
        if excess <= 0:
            return
        conn.execute(
            """
            DELETE FROM response_cache
            WHERE cache_key IN (
                SELECT cache_key FROM response_cache
                ORDER BY accessed_at ASC
                LIMIT ?
            )
            """,
            (excess,),
        )

    def get(self, key: str) -> tuple[int, dict[str, Any]] | None:
        if not self._enabled or not key:
            return None
        now = time.time()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT status, body_json, accessed_at FROM response_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if not row:
                return None
            if (now - float(row["accessed_at"])) > self._ttl_seconds:
                conn.execute("DELETE FROM response_cache WHERE cache_key = ?", (key,))
                conn.commit()
                return None
            conn.execute(
                "UPDATE response_cache SET accessed_at = ? WHERE cache_key = ?",
                (now, key),
            )
            conn.commit()
            try:
                body = json.loads(row["body_json"])
            except json.JSONDecodeError:
                conn.execute("DELETE FROM response_cache WHERE cache_key = ?", (key,))
                conn.commit()
                return None
            if not isinstance(body, dict):
                return None
            return int(row["status"]), body

    def set(self, key: str, status: int, body: dict[str, Any]) -> None:
        if not self._enabled or not key or status >= 400:
            return
        now = time.time()
        payload = json.dumps(body, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO response_cache (cache_key, status, body_json, created_at, accessed_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    status = excluded.status,
                    body_json = excluded.body_json,
                    created_at = excluded.created_at,
                    accessed_at = excluded.accessed_at
                """,
                (key, int(status), payload, now, now),
            )
            self._enforce_max_entries(conn)
            conn.commit()
