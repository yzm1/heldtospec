"""Async token-bucket rate limiter for throttling remote data source requests."""

import asyncio
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

from .models import RateLimitConfig, RateLimitStats


class TokenBucket:
    """
    Async token-bucket rate limiter.

    Throttles callers to at most ``config.requests_per_second`` requests per
    second, allowing short bursts up to ``config.burst_size`` tokens, and
    optionally caps the number of requests in flight via
    ``config.max_concurrent``.

    Usage:
        config = RateLimitConfig(requests_per_second=10, burst_size=20)
        limiter = TokenBucket(config)

        async with limiter.acquire():
            # Make rate-limited request
            pass
    """

    def __init__(self, config: RateLimitConfig) -> None:
        self._config = config
        self._capacity = float(config.burst_size or config.requests_per_second or 0)
        self._tokens = self._capacity
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()
        self._semaphore = (
            asyncio.Semaphore(config.max_concurrent) if config.max_concurrent else None
        )
        self._stats = RateLimitStats()

    @property
    def stats(self) -> RateLimitStats:
        """Snapshot of accumulated rate-limiting statistics."""
        return self._stats.model_copy()

    def _refill(self) -> None:
        rate = self._config.requests_per_second
        if not rate:
            return
        now = time.monotonic()
        elapsed = now - self._last_refill
        self._last_refill = now
        self._tokens = min(self._capacity, self._tokens + elapsed * rate)

    async def _wait_for_token(self) -> float:
        """Blocks until a token is available. Returns the time waited, in seconds."""
        rate = self._config.requests_per_second
        if not self._config.enabled or not rate:
            return 0.0

        waited = 0.0
        async with self._lock:
            while True:
                self._refill()
                if self._tokens >= 1:
                    self._tokens -= 1
                    return waited
                delay = (1 - self._tokens) / rate
                await asyncio.sleep(delay)
                waited += delay

    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[None]:
        """Async context manager: waits for rate-limit capacity, then yields.

        `enabled` gates the *whole* limiter. It used to be tested only inside
        `_wait_for_token`, so the concurrency cap still applied to a limiter the
        config had switched off:

            enabled=True,  max_concurrent=1   4 calls took 0.21s
            enabled=False, max_concurrent=1   4 calls took 0.20s
            enabled=False, no concurrency cap 4 calls took 0.05s

        A caller who set `enabled: false` on a `RateLimitConfig` was still
        serialised. Requests are still counted, because that is observability
        rather than throttling.
        """
        self._stats.total_requests += 1

        if not self._config.enabled:
            yield
            return

        if self._semaphore is not None:
            await self._semaphore.acquire()
        try:
            waited = await self._wait_for_token()
            if waited > 0:
                self._stats.throttled_count += 1
                wait_ms = waited * 1000
                n = self._stats.throttled_count
                self._stats.avg_wait_time_ms += (
                    wait_ms - self._stats.avg_wait_time_ms
                ) / n
                self._stats.max_wait_time_ms = max(
                    self._stats.max_wait_time_ms, wait_ms
                )
            yield
        finally:
            if self._semaphore is not None:
                self._semaphore.release()
