"""The instant the deadline is reached, the timeout has expired.

`TimeoutContext.is_expired` compares the clock against a deadline set on
entry, and the comparison is `>=`. That is the reading `--timeout` promises:
"you have N seconds" means at N seconds the time is up, which is the same
boundary the remote pre-flight uses for its stall deadline.

Mutation left it as the only survivor in this module, and no test could have
caught it: no real elapsed time lands exactly on a deadline, so `>` and `>=`
agree on every input a wall clock can produce. The clock is supplied instead.

This matters more than a fencepost usually does. `docs/TESTING_STRATEGY.md`
lists this module under reliability primitives -- "the thing that is supposed
to work when everything else is failing" -- and the recorded defect for it is
"a deadline that never fires, or fires between slices only". A boundary that
is off by one instant is the same failure in miniature: the check that was
meant to stop a run lets it through, and what it was protecting against is
whatever made the run slow in the first place.

The module scores 18 of 19 without this, which is worth saying plainly: a
reach of two test files did not mean it was poorly held. Reach counts files,
not rigour.
"""

from __future__ import annotations

import pytest

from heldtospec.timeout import context as context_module
from heldtospec.timeout.context import TimeoutContext


@pytest.fixture
def clock(monkeypatch):
    """A monotonic clock this test moves by hand.

    `context_module.time` *is* the stdlib `time` module -- there is no
    module-local name to patch, since the source calls `time.monotonic()` --
    so this replaces it process-wide for the duration. That is acceptable
    rather than ideal: pytest runs a worker's tests one at a time, and
    monkeypatch restores the original when the test ends. It would not be safe
    for anything reading the clock on a background thread.
    """
    now = {"t": 1000.0}
    monkeypatch.setattr(context_module.time, "monotonic", lambda: now["t"])
    return now


class TestTheBoundaryItself:
    def test_a_deadline_reached_exactly_has_expired(self, clock):
        """The one input where `>` and `>=` disagree."""
        with TimeoutContext(seconds=5.0) as ctx:
            clock["t"] = 1005.0

            assert ctx.is_expired is True, (
                "at exactly the deadline the time is up; `>` here lets a run "
                "past the limit it was given"
            )

    def test_an_instant_before_the_deadline_has_not(self, clock):
        with TimeoutContext(seconds=5.0) as ctx:
            clock["t"] = 1004.999

            assert ctx.is_expired is False

    def test_after_the_deadline_it_has(self, clock):
        with TimeoutContext(seconds=5.0) as ctx:
            clock["t"] = 1005.001

            assert ctx.is_expired is True


class TestWhatExpiryMeansAfterwards:
    def test_expiry_is_remembered_even_if_the_clock_goes_back(self, clock):
        """`_expired` latches, so a clock that jumps backwards -- a suspended
        container, an NTP step -- cannot un-expire a run that already timed
        out and reported it."""
        with TimeoutContext(seconds=5.0) as ctx:
            clock["t"] = 1005.0
            assert ctx.is_expired is True

            clock["t"] = 1000.0

            assert ctx.is_expired is True, "a backwards clock un-expired a timeout"

    def test_leaving_the_context_clears_the_deadline(self, clock):
        ctx = TimeoutContext(seconds=5.0)
        with ctx:
            clock["t"] = 1004.0

        clock["t"] = 9999.0

        assert ctx.is_expired is False, (
            "a context that has been left still reports expiry against a "
            "deadline it no longer has"
        )


def test_the_supplied_clock_is_what_the_context_reads(clock):
    """Guards the fixture: if the patch missed, every assertion above would
    be measuring the real clock and passing for the wrong reason."""
    with TimeoutContext(seconds=5.0) as ctx:
        assert ctx.remaining == pytest.approx(5.0)

        clock["t"] = 1002.0

        assert ctx.remaining == pytest.approx(3.0)
