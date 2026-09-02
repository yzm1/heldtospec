import asyncio
import time

import pytest
from pydantic import ValidationError

from heldtospec.ratelimit import RateLimitConfig, TokenBucket


@pytest.mark.asyncio
async def test_disabled_bucket_never_waits():
    config = RateLimitConfig(enabled=False, requests_per_second=1)
    bucket = TokenBucket(config)

    start = time.monotonic()
    for _ in range(5):
        async with bucket.acquire():
            pass
    assert time.monotonic() - start < 0.1
    assert bucket.stats.total_requests == 5
    assert bucket.stats.throttled_count == 0


@pytest.mark.asyncio
async def test_unlimited_bucket_never_waits():
    config = RateLimitConfig(requests_per_second=None)
    bucket = TokenBucket(config)

    start = time.monotonic()
    for _ in range(5):
        async with bucket.acquire():
            pass
    assert time.monotonic() - start < 0.1


@pytest.mark.asyncio
async def test_burst_is_free_then_throttles():
    config = RateLimitConfig(requests_per_second=10, burst_size=3)
    bucket = TokenBucket(config)

    start = time.monotonic()
    for _ in range(3):
        async with bucket.acquire():
            pass
    burst_elapsed = time.monotonic() - start
    assert burst_elapsed < 0.05  # burst tokens are free

    async with bucket.acquire():
        pass
    total_elapsed = time.monotonic() - start
    # the 4th request had to wait for a token to refill at 10/sec
    assert total_elapsed >= 0.05

    stats = bucket.stats
    assert stats.total_requests == 4
    assert stats.throttled_count == 1


@pytest.mark.asyncio
async def test_max_concurrent_limits_in_flight_requests():
    config = RateLimitConfig(requests_per_second=None, max_concurrent=2)
    bucket = TokenBucket(config)

    in_flight = 0
    max_observed = 0

    async def worker():
        nonlocal in_flight, max_observed
        async with bucket.acquire():
            in_flight += 1
            max_observed = max(max_observed, in_flight)
            await asyncio.sleep(0.02)
            in_flight -= 1

    await asyncio.gather(*(worker() for _ in range(6)))
    assert max_observed <= 2


@pytest.mark.asyncio
async def test_default_burst_size_derived_from_rate():
    config = RateLimitConfig(requests_per_second=5)
    assert config.burst_size == 10  # 2x rate per RateLimitConfig's own validator

    bucket = TokenBucket(config)
    start = time.monotonic()
    for _ in range(10):
        async with bucket.acquire():
            pass
    assert time.monotonic() - start < 0.1  # full burst capacity is free


@pytest.mark.asyncio
async def test_sub_one_rate_still_has_a_usable_burst_token():
    config = RateLimitConfig(requests_per_second=0.1)
    assert config.burst_size == 1
    bucket = TokenBucket(config)
    async with asyncio.timeout(0.1):
        async with bucket.acquire():
            pass


def test_rate_limit_config_rejects_unknown_options():
    with pytest.raises(ValidationError):
        RateLimitConfig(requests_per_second=1, request_per_second=2)


# --- `enabled` gated only half the limiter ----------------------------------
#
# `enabled` was tested inside `_wait_for_token` alone, so the concurrency cap
# still applied to a limiter the config had switched off:
#
#     enabled=True,  max_concurrent=1   4 calls took 0.21s
#     enabled=False, max_concurrent=1   4 calls took 0.20s
#     enabled=False, no concurrency cap 4 calls took 0.05s


class TestEnabledGatesTheWholeLimiter:
    @staticmethod
    async def _elapsed(config, calls=4, work=0.05):
        import asyncio
        import time

        from heldtospec.ratelimit.bucket import TokenBucket

        bucket = TokenBucket(config)

        async def one():
            async with bucket.acquire():
                await asyncio.sleep(work)

        start = time.monotonic()
        await asyncio.gather(*(one() for _ in range(calls)))
        return time.monotonic() - start, bucket

    @pytest.mark.asyncio
    async def test_disabled_does_not_apply_the_concurrency_cap(self):
        from heldtospec.ratelimit.models import RateLimitConfig

        elapsed, _ = await self._elapsed(
            RateLimitConfig(enabled=False, max_concurrent=1)
        )
        # Serialised, four 50ms calls would take ~0.2s; concurrent, ~0.05s.
        assert elapsed < 0.15, f"still serialised: {elapsed:.2f}s"

    @pytest.mark.asyncio
    async def test_enabled_still_applies_the_concurrency_cap(self):
        """The guard against disabling the limiter altogether."""
        from heldtospec.ratelimit.models import RateLimitConfig

        elapsed, _ = await self._elapsed(
            RateLimitConfig(enabled=True, max_concurrent=1)
        )
        assert elapsed >= 0.15, f"cap not applied: {elapsed:.2f}s"

    @pytest.mark.asyncio
    async def test_disabled_does_not_throttle(self):
        from heldtospec.ratelimit.models import RateLimitConfig

        elapsed, _ = await self._elapsed(
            RateLimitConfig(enabled=False, requests_per_second=20, burst_size=1)
        )
        assert elapsed < 0.15, f"still throttled: {elapsed:.2f}s"

    @pytest.mark.asyncio
    async def test_enabled_still_throttles(self):
        from heldtospec.ratelimit.models import RateLimitConfig

        elapsed, _ = await self._elapsed(
            RateLimitConfig(enabled=True, requests_per_second=20, burst_size=1)
        )
        assert elapsed >= 0.15, f"not throttled: {elapsed:.2f}s"

    @pytest.mark.asyncio
    async def test_requests_are_still_counted_when_disabled(self):
        """Counting is observability, not throttling."""
        from heldtospec.ratelimit.models import RateLimitConfig

        _, bucket = await self._elapsed(
            RateLimitConfig(enabled=False, max_concurrent=1), calls=3, work=0.0
        )
        assert bucket.stats.total_requests == 3

    @pytest.mark.asyncio
    async def test_a_disabled_limiter_records_no_throttling(self):
        from heldtospec.ratelimit.models import RateLimitConfig

        _, bucket = await self._elapsed(
            RateLimitConfig(enabled=False, requests_per_second=1, burst_size=1),
            calls=3,
            work=0.0,
        )
        assert bucket.stats.throttled_count == 0
