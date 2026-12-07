"""Each evaluation handler must poll the deadline and the cancellation token.

Findings 458, 459 and 460 were all the same defect in different places: a
cooperative check that existed, was correct, and was not polled anywhere useful.
Each was found only by constructing a dataset slow enough to interrupt, which is
an expensive and machine-dependent way to ask a structural question.

This asks it directly. An *already-expired* timeout context and an
*already-cancelled* token are handed to each handler; a handler with a checkpoint
raises, and one without returns results as though nothing had happened.

`scope: table` yields a single slice, so its handler's loop over metrics is the
only place a checkpoint can go - the outer per-slice check runs once, before any
metric. The column handler was given one in 458 and the slice handler was not,
which left the two paths disagreeing about whether a long task can be
interrupted.
"""

import polars as pl
import pytest

from heldtospec.cancellation import CancellationToken
from heldtospec.config import AnalysisTask
from heldtospec.errors import OperationCancelledError, TimeoutExpiredError
from heldtospec.evaluator import (
    EVALUATION_HANDLERS,
    _evaluate_iterative_column_metrics,
    _evaluate_predictor_target,
    _evaluate_slice_aggregate,
)
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.timeout import TimeoutContext

discover_and_load_all_metrics()

FRAME = pl.LazyFrame({"a": [1.0, 2.0, 3.0], "b": [4.0, 5.0, 6.0]})

#: handler name -> (callable, task, data). The data differs: the
#: predictor/target handler takes a `(frame, series)` pair rather than a frame.
HANDLERS = {
    "_evaluate_slice_aggregate": (
        _evaluate_slice_aggregate,
        AnalysisTask(
            name="t",
            data_source_name="s",
            scope="table",
            default_metrics=["row_count", "duplicate_row_count"],
        ),
        FRAME,
    ),
    "_evaluate_iterative_column_metrics": (
        _evaluate_iterative_column_metrics,
        AnalysisTask(
            name="t",
            data_source_name="s",
            scope="each_column",
            default_metrics=["column_mean", "column_max"],
        ),
        FRAME,
    ),
    "_evaluate_predictor_target": (
        _evaluate_predictor_target,
        AnalysisTask(
            name="t",
            data_source_name="s",
            scope="correlation",
            default_metrics=["pearson_r"],
        ),
        (pl.LazyFrame({"a": [1.0, 2.0, 3.0]}), pl.Series("y", [2.0, 4.0, 6.0])),
    ),
}


def test_every_dispatched_handler_is_covered():
    """Derived from `EVALUATION_HANDLERS`, not from the dict above.

    A fourth handler added to the dispatch map and not to this file would
    otherwise be uncovered in exactly the way the third one was: 458-460 fixed
    one handler, 461 found the second still unpolled, and this found the third.
    Listing them by hand is how that keeps happening.
    """
    dispatched = {handler.__name__ for handler in EVALUATION_HANDLERS.values()}
    assert dispatched <= set(HANDLERS), (
        f"evaluation handlers with no checkpoint test: {sorted(dispatched - set(HANDLERS))}"
    )


@pytest.fixture
def expired():
    """A context whose deadline has already passed.

    Waits until the context says so rather than sleeping a fixed time: on
    Windows, Python 3.10's monotonic clock ticks every 15.6 ms, so a 10 ms
    sleep could read as no time at all and the deadline had not passed.
    """
    import time

    context = TimeoutContext(seconds=0.001)
    with context:
        give_up = time.perf_counter() + 5
        while not context.is_expired:
            assert time.perf_counter() < give_up, "the deadline never passed"
            time.sleep(0.005)
        yield context


@pytest.mark.parametrize("name", sorted(HANDLERS))
def test_the_handler_notices_an_expired_deadline(name, expired):
    handler, task, data = HANDLERS[name]
    with pytest.raises(TimeoutExpiredError):
        handler(data, task, {}, None, timeout_ctx=expired)


@pytest.mark.parametrize("name", sorted(HANDLERS))
def test_the_handler_notices_a_cancelled_token(name):
    handler, task, data = HANDLERS[name]
    token = CancellationToken()
    token.cancel()
    with pytest.raises(OperationCancelledError):
        handler(data, task, {}, None, cancellation_token=token)


@pytest.mark.parametrize("name", sorted(HANDLERS))
def test_the_handler_runs_normally_without_either(name):
    """Over-eager checking would be its own defect: with no deadline and no
    token the handler must simply do its work."""
    handler, task, data = HANDLERS[name]
    results = handler(data, task, {}, None)
    assert results, f"{name} produced no results at all"
    assert all(row.get("error") is None for row in results), results


@pytest.mark.parametrize("name", sorted(HANDLERS))
def test_a_live_deadline_does_not_fire(name):
    """A generous budget must not trip."""
    handler, task, data = HANDLERS[name]
    with TimeoutContext(seconds=120) as context:
        results = handler(data, task, {}, None, timeout_ctx=context)
    assert results
