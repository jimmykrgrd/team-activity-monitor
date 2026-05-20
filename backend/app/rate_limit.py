"""Simple in-memory rate limiting for API routes."""

from __future__ import annotations

import threading
import time
from collections import defaultdict

_LOCK = threading.Lock()
_BUCKETS: dict[str, list[float]] = defaultdict(list)


def check_rate_limit(client_key: str, *, limit: int, window_seconds: float = 60.0) -> bool:
    """Return True if the request is allowed."""
    if limit <= 0:
        return True
    now = time.monotonic()
    cutoff = now - window_seconds
    with _LOCK:
        hits = _BUCKETS[client_key]
        _BUCKETS[client_key] = [t for t in hits if t > cutoff]
        if len(_BUCKETS[client_key]) >= limit:
            return False
        _BUCKETS[client_key].append(now)
        return True


def reset_rate_limits() -> None:
    """Clear buckets — for tests."""
    with _LOCK:
        _BUCKETS.clear()
