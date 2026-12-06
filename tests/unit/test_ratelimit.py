import asyncio

import pytest
from pydantic import ValidationError

from heldtospec.ratelimit import RateLimitConfig, TokenBucket


@pytest.mark.asyncio
async def test_disabled_bucket_never_waits():
    config = RateLimitConfig(enabled=False, requests_per_second=1)
    bucket = TokenBucket(config)

    for _ in range(5):
        async with bucket.acquire():
            pass

    assert bucket.stats.total_requests == 5
    assert bucket.stats.throttled_count == 0
    assert bucket.stats.max_wait_time_ms == 0


@pytest.mark.asyncio
async def test_unlimited_bucket_never_waits():
    config = RateLimitConfig(requests_per_second=None)
    bucket = TokenBucket(config)

    for _ in range(5):
        async with bucket.acquire():
            pass

    assert bucket.stats.throttled_count == 0
    assert bucket.stats.max_wait_time_ms == 0


@pytest.mark.asyncio
async def test_burst_is_free_then_throttles():
    config = RateLimitConfig(requests_per_second=10, burst_size=3)
    bucket = TokenBucket(config)

    for _ in range(3):
        async with bucket.acquire():
            pass

    # The burst is free, and the limiter's own counter says so. This read the
    # wall clock instead -- `burst_elapsed < 0.05` -- which asks the machine
    # rather than the limiter and answers differently under load.
    assert bucket.stats.throttled_count == 0, bucket.stats

    async with bucket.acquire():
        pass

    # The fourth request had to wait for a token to refill at 10/sec.
    stats = bucket.stats
    assert stats.total_requests == 4
    assert stats.throttled_count == 1
    assert stats.max_wait_time_ms > 0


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
    for _ in range(10):
        async with bucket.acquire():
            pass

    # The full burst capacity is free, said by the limiter rather than by the
    # clock: ten requests against ten tokens wait for nothing.
    assert bucket.stats.total_requests == 10
    assert bucket.stats.throttled_count == 0, bucket.stats


@pytest.mark.asyncio
async def test_sub_one_rate_still_has_a_usable_burst_token():
    config = RateLimitConfig(requests_per_second=0.1)
    assert config.burst_size == 1
    bucket = TokenBucket(config)

    async def take_token():
        async with bucket.acquire():
            pass

    await asyncio.wait_for(take_token(), timeout=0.1)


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
    async def _observe(config, calls=4, work=0.005):
        """Run `calls` requests and report the most that were ever in flight.

        This used to return the wall clock, and every assertion below compared
        it against a 0.15s threshold derived from "four 50ms calls, serialised
        or not". That reads the right property through the wrong instrument:
        under `-n auto`, which is how the suite is run, four concurrent calls
        on a busy sixteen-core machine can take longer than four serialised
        ones on an idle one, and the test says the cap was applied when it was
        not.

        The cap is about concurrency, so concurrency is what is counted. The
        sibling `test_max_concurrent_limits_in_flight_requests` already did it
        this way. asyncio is single-threaded, so the counter cannot be
        interleaved between the increment and the maximum.

        The per-call sleep only has to be long enough that the calls overlap
        when nothing stops them, not long enough to be measured -- so it is
        ten times shorter than it was, and the tests are faster as well as
        deterministic.
        """
        import asyncio

        from heldtospec.ratelimit.bucket import TokenBucket

        bucket = TokenBucket(config)
        in_flight = 0
        most_in_flight = 0

        async def one():
            nonlocal in_flight, most_in_flight
            async with bucket.acquire():
                in_flight += 1
                most_in_flight = max(most_in_flight, in_flight)
                await asyncio.sleep(work)
                in_flight -= 1

        await asyncio.gather(*(one() for _ in range(calls)))
        return most_in_flight, bucket

    @pytest.mark.asyncio
    async def test_disabled_does_not_apply_the_concurrency_cap(self):
        from heldtospec.ratelimit.models import RateLimitConfig

        most_in_flight, _ = await self._observe(
            RateLimitConfig(enabled=False, max_concurrent=1)
        )

        assert most_in_flight > 1, "still serialised despite enabled=false"

    @pytest.mark.asyncio
    async def test_enabled_still_applies_the_concurrency_cap(self):
        """The guard against disabling the limiter altogether."""
        from heldtospec.ratelimit.models import RateLimitConfig

        most_in_flight, _ = await self._observe(
            RateLimitConfig(enabled=True, max_concurrent=1)
        )

        assert most_in_flight == 1, f"{most_in_flight} were in flight at once"

    @pytest.mark.asyncio
    async def test_disabled_does_not_throttle(self):
        from heldtospec.ratelimit.models import RateLimitConfig

        _, bucket = await self._observe(
            RateLimitConfig(enabled=False, requests_per_second=20, burst_size=1)
        )

        assert bucket.stats.throttled_count == 0, bucket.stats
        assert bucket.stats.max_wait_time_ms == 0

    @pytest.mark.asyncio
    async def test_enabled_still_throttles(self):
        from heldtospec.ratelimit.models import RateLimitConfig

        _, bucket = await self._observe(
            RateLimitConfig(enabled=True, requests_per_second=20, burst_size=1)
        )

        # One burst token, then a token every 50ms at 20/sec: three of the
        # four calls wait, and the stat is the limiter's own arithmetic
        # rather than a reading of the clock.
        assert bucket.stats.throttled_count == 3, bucket.stats
        assert bucket.stats.max_wait_time_ms > 0

    @pytest.mark.asyncio
    async def test_requests_are_still_counted_when_disabled(self):
        """Counting is observability, not throttling."""
        from heldtospec.ratelimit.models import RateLimitConfig

        _, bucket = await self._observe(
            RateLimitConfig(enabled=False, max_concurrent=1), calls=3, work=0.0
        )
        assert bucket.stats.total_requests == 3

    @pytest.mark.asyncio
    async def test_a_disabled_limiter_records_no_throttling(self):
        from heldtospec.ratelimit.models import RateLimitConfig

        _, bucket = await self._observe(
            RateLimitConfig(enabled=False, requests_per_second=1, burst_size=1),
            calls=3,
            work=0.0,
        )
        assert bucket.stats.throttled_count == 0
