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

from quivra.cancellation import CancellationToken
from quivra.config import AnalysisTask
from quivra.errors import OperationCancelledError, TimeoutExpiredError
from quivra.evaluator import (
    _evaluate_iterative_column_metrics,
    _evaluate_slice_aggregate,
)
from quivra.metric_loader import discover_and_load_all_metrics
from quivra.timeout import TimeoutContext

discover_and_load_all_metrics()

FRAME = pl.LazyFrame({"a": [1.0, 2.0, 3.0], "b": [4.0, 5.0, 6.0]})

HANDLERS = {
    "slice_aggregate": (
        _evaluate_slice_aggregate,
        AnalysisTask(
            name="t",
            data_source_name="s",
            scope="table",
            default_metrics=["row_count", "duplicate_row_count"],
        ),
    ),
    "iterative_column": (
        _evaluate_iterative_column_metrics,
        AnalysisTask(
            name="t",
            data_source_name="s",
            scope="each_column",
            default_metrics=["column_mean", "column_max"],
        ),
    ),
}


@pytest.fixture
def expired():
    """A context whose deadline has already passed."""
    context = TimeoutContext(seconds=0.001)
    with context:
        time_to_expire = context
        import time

        time.sleep(0.01)
        yield time_to_expire


@pytest.mark.parametrize("name", sorted(HANDLERS))
def test_the_handler_notices_an_expired_deadline(name, expired):
    handler, task = HANDLERS[name]
    with pytest.raises(TimeoutExpiredError):
        handler(FRAME, task, {}, None, timeout_ctx=expired)


@pytest.mark.parametrize("name", sorted(HANDLERS))
def test_the_handler_notices_a_cancelled_token(name):
    handler, task = HANDLERS[name]
    token = CancellationToken()
    token.cancel()
    with pytest.raises(OperationCancelledError):
        handler(FRAME, task, {}, None, cancellation_token=token)


@pytest.mark.parametrize("name", sorted(HANDLERS))
def test_the_handler_runs_normally_without_either(name):
    """Over-eager checking would be its own defect: with no deadline and no
    token the handler must simply do its work."""
    handler, task = HANDLERS[name]
    results = handler(FRAME, task, {}, None)
    assert results, f"{name} produced no results at all"
    assert all(row.get("error") is None for row in results), results


@pytest.mark.parametrize("name", sorted(HANDLERS))
def test_a_live_deadline_does_not_fire(name):
    """A generous budget must not trip."""
    handler, task = HANDLERS[name]
    with TimeoutContext(seconds=120) as context:
        results = handler(FRAME, task, {}, None, timeout_ctx=context)
    assert results
