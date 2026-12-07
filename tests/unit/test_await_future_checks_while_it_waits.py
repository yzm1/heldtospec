"""`_await_future` must notice cancellation and the deadline while blocked.

`future.result()` with no timeout blocks until the worker finishes, so the
cancellation and timeout checks around it only ran *between* slices. Under
`--parallel` with `scope: each_column` there is one slice, one future, and
therefore one check -- taken before the wait began. The docstring on
`_await_future` records the measurement: `--timeout 1` on a 3M-row file exited
0 after 9.65s with one task, and 8 after 4.88s with six.

The fix polls with `_FUTURE_POLL_SECONDS` and re-checks on every expiry. None
of that was covered: of the six core runtime files the coverage gate names,
`evaluator.py` was the only one below both thresholds at 82.5% lines and 74.2%
branches, and every line of this function's `except` handling was unexecuted.
The aggregate passed because the other five average far higher.

A worker is not interrupted here -- a pool task cannot be -- so these tests
assert what the function does with a future that has not finished, and with one
that failed, which is exactly the shape the real call sees.
"""

from __future__ import annotations

from concurrent.futures import TimeoutError as FutureTimeout

import pytest

from heldtospec.cancellation import CancellationToken
from heldtospec.errors import OperationCancelledError, TimeoutExpiredError
from heldtospec.evaluator import _await_future


class _NeverFinishes:
    """A future whose worker is still running when the poll expires.

    Bounded deliberately. Without the checks in the handler the loop never
    exits, so an unbounded fake turns a regression into a hung job that CI
    kills at its own timeout with nothing to read. This fails on the spot and
    says why.
    """

    #: Far more polls than a correct implementation needs -- it checks on the
    #: first expiry -- and few enough to fail quickly.
    LIMIT = 50

    def __init__(self) -> None:
        self.polls = 0

    def result(self, timeout: float | None = None) -> list[dict[str, object]]:
        self.polls += 1
        if self.polls > self.LIMIT:
            raise AssertionError(
                f"_await_future polled {self.polls} times without acting on the "
                "cancellation token or the deadline; it is blocking exactly as "
                "it did before the poll loop was added"
            )
        raise FutureTimeout


class _Failed:
    """A future whose worker raised."""

    def __init__(self, error: BaseException) -> None:
        self.error = error

    def result(self, timeout: float | None = None) -> list[dict[str, object]]:
        raise self.error


class _Finished:
    def result(self, timeout: float | None = None) -> list[dict[str, object]]:
        return [{"metric": "row_count", "value": 3}]


class _Deadline:
    """A timeout context that has already expired."""

    def check(self) -> None:
        raise TimeoutExpiredError("deadline exceeded")


def test_a_result_that_is_ready_is_returned():
    assert _await_future(_Finished()) == [{"metric": "row_count", "value": 3}]


def test_cancellation_is_noticed_while_the_worker_is_still_running():
    """Before the fix this blocked in `result()` and never looked."""
    token = CancellationToken()
    token.cancel()
    future = _NeverFinishes()

    with pytest.raises(OperationCancelledError):
        _await_future(future, None, token)

    # The count is the assertion, not decoration. Removing the check from the
    # `FutureTimeout` handler still raises `OperationCancelledError` here --
    # the bounded fake eventually raises, and the `except Exception` handler
    # below it checks the same token -- so only the number of polls
    # distinguishes "noticed on the first expiry" from "noticed once the
    # worker finally gave up", which is the whole bug.
    assert future.polls <= 2, (
        f"cancellation was noticed after {future.polls} polls; a run that is "
        "already cancelled should stop at the first expiry"
    )


def test_the_deadline_is_noticed_while_the_worker_is_still_running():
    future = _NeverFinishes()

    with pytest.raises(TimeoutExpiredError):
        _await_future(future, _Deadline(), None)

    assert future.polls >= 1


def test_a_worker_that_died_under_cancellation_reports_the_cancellation():
    """A pool killed by a signal raises something opaque; the cause is the
    cancellation, and reporting the worker's error would hide it."""
    token = CancellationToken()
    token.cancel()

    with pytest.raises(OperationCancelledError):
        _await_future(_Failed(BrokenPipeError("worker vanished")), None, token)


def test_a_worker_that_died_on_its_own_reports_its_own_error():
    """Without a cancellation, the slice failure is the real cause."""
    with pytest.raises(BrokenPipeError, match="worker vanished"):
        _await_future(
            _Failed(BrokenPipeError("worker vanished")), None, CancellationToken()
        )


def test_a_worker_interrupted_inside_a_metric_reports_the_cancellation():
    """Pool workers catch KeyboardInterrupt from the task and send it back
    through the future. Uncaught, it reached `__main__` and a Ctrl-C on a
    parallel run exited 130 or 9 depending on where the worker was."""
    token = CancellationToken()
    token.cancel()

    # Caught here, or a regression would interrupt the whole pytest session
    # instead of failing this test.
    try:
        with pytest.raises(OperationCancelledError):
            _await_future(_Failed(KeyboardInterrupt()), None, token)
    except KeyboardInterrupt:
        pytest.fail("the worker's KeyboardInterrupt escaped a cancelled run")


def test_an_interrupt_without_a_cancellation_is_not_swallowed():
    """No token was cancelled, so nothing asked for a clean stop: the
    interrupt keeps going rather than turning into a cancellation."""
    with pytest.raises(KeyboardInterrupt):
        _await_future(_Failed(KeyboardInterrupt()), None, CancellationToken())
