"""How much failure a run tolerates, and what it says about each one.

`ResilientExecutor` holds the degradation policy: how many failures a run may
absorb before it stops, and what reaches the log on the way. Two decisions
survived mutation.

The boundary reads as a promise. `max_failure_percentage: 0.5` says *up to
half may fail*, so exactly half is inside the budget and the comparison is
`>`. `>=` aborts a run that is precisely at the limit its operator chose --
the one value they thought about, and the one a policy is most likely to be
set to.

The other survivor loses the reason. When a failure arrives with a real
exception, `error or Exception("Unknown failure")` keeps it; `and` replaces it
with the placeholder, so the log line that is *the only record* of a swallowed
failure under degradation says nothing about what went wrong. The code
comments say as much where they explain why the message is logged in full
rather than restated: "swallowed under degradation, so this line is the only
record of it".
"""

from __future__ import annotations

import logging

import pytest

from heldtospec.config.models import DegradationPolicy
from heldtospec.resilience import ResilientExecutor


def executor(**policy) -> ResilientExecutor:
    return ResilientExecutor(DegradationPolicy(continue_on_error=True, **policy))


class TestTheFailurePercentageBoundary:
    def test_exactly_the_configured_share_is_within_budget(self):
        """Two failures in four, against a budget of one half."""
        resilience = executor(max_failure_percentage=0.5)
        resilience.total_count = 4

        resilience.record_result(False, Exception("one"), "t1")
        resilience.record_result(False, Exception("two"), "t2")

        assert resilience.failure_count == 2

    def test_over_the_configured_share_aborts(self):
        """The other side of the same boundary, so "allowed" is about the
        budget rather than about the check never firing."""
        resilience = executor(max_failure_percentage=0.5)
        resilience.total_count = 4

        resilience.record_result(False, Exception("one"), "t1")
        resilience.record_result(False, Exception("two"), "t2")

        with pytest.raises(RuntimeError, match="Max failure percentage"):
            resilience.record_result(False, Exception("three"), "t3")

    def test_a_failure_before_any_total_is_known_does_not_divide_by_zero(self):
        """`total_count > 0` is the division guard, not a formality.

        `total_count` is set when work is handed to the executor, and
        `record_result` can be called before that -- `map()` does it for a
        source that failed to load. With the guard weakened to `>= 0` the
        percentage check runs anyway and computes `failure_count / 0`, so a
        policy that merely *mentions* a percentage turns the first failure
        into a ZeroDivisionError instead of a recorded one.
        """
        resilience = executor(max_failure_percentage=0.5)
        assert resilience.total_count == 0

        resilience.record_result(False, Exception("boom"), "t1")

        assert resilience.failure_count == 1

    def test_no_percentage_configured_means_no_percentage_limit(self):
        resilience = executor()
        resilience.total_count = 2

        resilience.record_result(False, Exception("one"), "t1")
        resilience.record_result(False, Exception("two"), "t2")

        assert resilience.failure_count == 2

    def test_a_count_budget_is_a_maximum_not_a_ceiling_to_reach(self):
        """`max_failures: 1` tolerates one failure and stops at the second.

        Held beside the percentage because the two read the same way and are
        the two halves of the same promise.
        """
        resilience = executor(max_failures=1)

        resilience.record_result(False, Exception("one"), "t1")

        with pytest.raises(RuntimeError, match="Max failures"):
            resilience.record_result(False, Exception("two"), "t2")


class TestWhatTheLogSaysAboutASwallowedFailure:
    def test_the_original_error_survives(self, caplog):
        """Under degradation this line is the only record of the failure."""
        resilience = executor()

        with caplog.at_level(logging.ERROR, logger="heldtospec"):
            resilience.record_result(False, Exception("orders.csv is empty"), "t1")

        assert "orders.csv is empty" in caplog.text, caplog.text
        assert "Unknown failure" not in caplog.text, caplog.text

    def test_a_string_error_is_carried_too(self, caplog):
        """Callers pass either; both have to reach the log."""
        resilience = executor()

        with caplog.at_level(logging.ERROR, logger="heldtospec"):
            resilience.record_result(False, "connection refused", "t1")

        assert "connection refused" in caplog.text, caplog.text

    def test_no_error_at_all_gets_the_placeholder(self, caplog):
        """The case the fallback exists for -- and the only one it should
        cover."""
        resilience = executor()

        with caplog.at_level(logging.ERROR, logger="heldtospec"):
            resilience.record_result(False, None, "t1")

        assert "Unknown failure" in caplog.text, caplog.text

    def test_the_task_is_named(self, caplog):
        """Naming the task is what this layer adds over the error itself."""
        resilience = executor()

        with caplog.at_level(logging.ERROR, logger="heldtospec"):
            resilience.record_result(False, Exception("boom"), "nightly_orders")

        assert "nightly_orders" in caplog.text
