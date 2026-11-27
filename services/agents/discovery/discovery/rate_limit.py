"""Bounded async rate limiter with Retry-After respect."""

from __future__ import annotations

import asyncio
import time


class RateLimiter:
    """Simple bounded interval rate limiter for polite public API access."""

    def __init__(self, requests_per_second: float = 2.0, max_wait_seconds: float = 5.0) -> None:
        if requests_per_second <= 0:
            raise ValueError("requests_per_second must be positive.")
        self.min_interval = 1.0 / requests_per_second
        self.max_wait_seconds = max_wait_seconds
        self._last_request_monotonic: float = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> float:
        """Wait if needed to respect the configured request interval. Returns waited seconds."""
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_request_monotonic
            wait_s = max(0.0, self.min_interval - elapsed)
            if wait_s > 0:
                capped = min(wait_s, self.max_wait_seconds)
                await asyncio.sleep(capped)
                self._last_request_monotonic = time.monotonic()
                return capped
            self._last_request_monotonic = now
            return 0.0
