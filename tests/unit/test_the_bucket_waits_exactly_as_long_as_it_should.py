"""How long the limiter waits, not merely that it waited.

`test_ratelimit.py` was rewritten to ask the limiter what it did -- how many
requests were throttled, how many ran at once -- instead of timing it with a
wall clock, because those bounds were tight enough to fail under `-n auto`.
That fixed the flakiness and it left something behind: mutation on
`ratelimit/bucket.py` still scored 75%, and every survivor was *arithmetic*.

    self._tokens = min(capacity, self._tokens + elapsed * rate)
    delay = (1 - self._tokens) / rate
    wait_ms = waited * 1000
    avg += (wait_ms - avg) / n

Counting throttles holds the control flow and says nothing about the amounts.
The old timing assertions covered them by accident -- badly, and only to the
nearest tenth of a second.

So the clock comes back, supplied rather than observed. `time.monotonic` is
patched on the module and `asyncio.sleep` advances it, which makes every one
of these exact: at ten requests a second, a bucket with no tokens waits
0.1 seconds, and `max_wait_time_ms` is 100.0 and not 10.0 or 100000.0. The
same arithmetic that was untestable against a real clock is exactly testable
against one the test owns.
"""

from __future__ import annotations

import pytest

from heldtospec.ratelimit import RateLimitConfig, TokenBucket
from heldtospec.ratelimit import bucket as bucket_module

RATE = 10.0


@pytest.fixture
def clock(monkeypatch):
    """A monotonic clock the test moves, which `asyncio.sleep` advances.

    Without the sleep patch the refill loop would spin: it sleeps for the
    shortfall and then re-reads a clock that never moved.

    Both names resolve to the stdlib modules -- the source calls
    `time.monotonic()` and `asyncio.sleep()`, so there is nothing
    module-local to patch -- which makes these process-wide for the duration.
    Acceptable because a worker runs its tests one at a time and monkeypatch
    restores them; not safe for anything sleeping on another thread.
    """
    now = {"t": 500.0}

    async def sleep(delay, *args, **kwargs):
        now["t"] += delay

    monkeypatch.setattr(bucket_module.time, "monotonic", lambda: now["t"])
    monkeypatch.setattr(bucket_module.asyncio, "sleep", sleep)
    return now


def limiter(burst: int = 1) -> TokenBucket:
    return TokenBucket(
        RateLimitConfig(requests_per_second=RATE, burst_size=burst, enabled=True)
    )


async def take(bucket: TokenBucket) -> None:
    async with bucket.acquire():
        pass


@pytest.mark.asyncio
async def test_a_bucket_with_no_tokens_waits_one_over_the_rate(clock):
    """`delay = (1 - tokens) / rate`, with tokens at zero: 0.1s at 10/sec."""
    bucket = limiter()
    await take(bucket)  # spends the single burst token

    await take(bucket)

    assert bucket.stats.max_wait_time_ms == pytest.approx(1000 / RATE)


@pytest.mark.asyncio
async def test_a_partly_refilled_bucket_waits_only_for_the_shortfall(clock):
    """The case that separates `1 - tokens` from `1 + tokens`.

    With the bucket empty, both spellings give the same answer, which is why
    the test above cannot see that mutation. Half a token in hand, the wait is
    for the missing half.
    """
    bucket = limiter()
    await take(bucket)

    clock["t"] += 0.05  # half a token at 10/sec

    await take(bucket)

    assert bucket.stats.max_wait_time_ms == pytest.approx(0.5 / RATE * 1000)


@pytest.mark.asyncio
async def test_waiting_long_enough_costs_nothing(clock):
    """`tokens + elapsed * rate`: a full second at 10/sec refills the cap, so
    the next request is free. `elapsed / rate` would leave it short."""
    bucket = limiter()
    await take(bucket)

    clock["t"] += 1.0

    await take(bucket)

    assert bucket.stats.throttled_count == 0, bucket.stats
    assert bucket.stats.max_wait_time_ms == 0


@pytest.mark.asyncio
async def test_the_refill_is_capped_at_the_burst_size(clock):
    """`min(capacity, ...)`: an idle hour does not buy an hour of requests."""
    bucket = limiter(burst=2)
    clock["t"] += 3600.0

    await take(bucket)
    await take(bucket)
    await take(bucket)

    assert bucket.stats.throttled_count == 1, (
        f"the bucket banked more than its burst of 2: {bucket.stats}"
    )


@pytest.mark.asyncio
async def test_the_average_wait_is_the_mean_of_the_waits(clock):
    """`avg += (wait_ms - avg) / n` is a running mean; `+` or `*` there gives
    a number that is not any average of anything."""
    bucket = limiter()
    await take(bucket)

    await take(bucket)  # empty: waits 0.1s
    clock["t"] += 0.05
    await take(bucket)  # half a token: waits 0.05s

    assert bucket.stats.throttled_count == 2
    assert bucket.stats.avg_wait_time_ms == pytest.approx((100.0 + 50.0) / 2)
    assert bucket.stats.max_wait_time_ms == pytest.approx(100.0)


@pytest.mark.asyncio
async def test_the_supplied_clock_is_what_the_bucket_reads(clock):
    """Guards the fixture. If either patch missed, the assertions above would
    be timing a real clock and agreeing with it by luck.
    """
    bucket = limiter()
    await take(bucket)

    before = clock["t"]
    await take(bucket)

    assert clock["t"] == pytest.approx(before + 1 / RATE), (
        "the bucket did not sleep on the supplied clock"
    )
