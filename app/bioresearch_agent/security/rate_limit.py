from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
from time import monotonic


class ProcessRateLimiter:
    """Fixed-window per-client limiter; use a shared store for multi-worker deployment."""

    def __init__(self, limit: int = 60, window_seconds: int = 60):
        if limit < 1 or window_seconds < 1:
            raise ValueError("Rate limit and window must be positive")
        self.limit = limit
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, client: str, now: float | None = None) -> tuple[bool, int]:
        current = monotonic() if now is None else now
        cutoff = current - self.window_seconds
        with self._lock:
            hits = self._hits[client]
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self.limit:
                return False, max(1, int(hits[0] + self.window_seconds - current + 0.999))
            hits.append(current)
            return True, 0
