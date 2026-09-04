"""A slice with no rows produces no records, and one with rows produces some.

`evaluator.py` scored 20 of 31 operator mutants killed -- the lowest of the
modules that decide a verdict. Four survivors sat on one expression, the check
that decides whether a slice is empty:

    is_slice_empty = (
        not slice_schema.names()
        or data_slice.select(pl.len()).collect().item() == 0
    )

Turning that `or` into `and` requires *both* to be true, so a frame that has
columns and no rows stops counting as empty and gets measured. Every test that
reached this function sent a populated frame, where both operands are false and
the two spellings agree, or a frame with no columns at all, where both are true.
The shape that separates them -- columns present, rows absent -- is exactly what
a filter that matched nothing produces, which is the common case in production
and the one nobody built.

Measuring an empty slice is not a crash; it is a row of results computed over
no data, which then meets a threshold and passes.

Two mutants in the module are left, both argued rather than chased.

`if cancellation_token is not None` narrowed to `if cancellation_token` is
equivalent: `CancellationToken` defines neither `__bool__` nor `__len__`, so
every instance is truthy and the two spellings cannot disagree -- checked on a
fresh token and a cancelled one, both truthy.

`isinstance(data_slice, tuple) and task_config.scope in (...)` widened to `or`
needs a slice that is a tuple under a non-correlation scope, or a
non-tuple non-frame under a correlation one. No strategy produces either; the
branch's own comment says as much ("Should not happen with current
strategies"). Reaching it would mean constructing a slice shape the scope layer
cannot emit, which tests the test rather than the code.
"""

from __future__ import annotations

import polars as pl
import pytest

import heldtospec.metrics  # noqa: F401 - registers the built-ins the task names
from heldtospec.config import AnalysisTask
from heldtospec.evaluator import _process_slice_safe, yield_analysis_task_results

TASK = AnalysisTask(name="t", dataset="d", scope="table", checks=["row_count"])


def _records(frame: pl.LazyFrame) -> list[dict]:
    return _process_slice_safe(frame, {"task_name": "t"}, TASK, {}, False, False)


@pytest.mark.parametrize(
    "frame,label",
    [
        (
            pl.LazyFrame(
                {"id": [], "email": []}, schema={"id": pl.Int64, "email": pl.String}
            ),
            "columns present, no rows -- what a filter matching nothing produces",
        ),
        (pl.LazyFrame(), "no columns at all"),
    ],
)
def test_a_slice_with_no_rows_is_skipped(frame: pl.LazyFrame, label: str):
    assert _records(frame) == [], (
        f"a slice with {label} was measured rather than skipped; a metric over "
        "no data still produces a number, and that number meets a threshold"
    )


def test_a_slice_with_rows_is_measured():
    """The other side. Without it the tests above pass on an evaluator that
    skips everything."""
    records = _records(pl.LazyFrame({"id": [1, 2, 3]}))

    assert len(records) == 1, records
    assert records[0]["metric"] == "row_count", records[0]
    assert records[0]["value"] == 3, records[0]


#: The correlation scopes hand `_process_slice_safe` a pair rather than a
#: frame, and that branch has its own copy of the emptiness check -- three of
#: its operands survived mutation because nothing ever sent a pair.
PAIR_TASK = AnalysisTask(
    name="t", dataset="d", scope="correlation", checks=["correlation_bounds"]
)


def _pair_records(x: pl.LazyFrame, y: pl.Series) -> list[dict]:
    return _process_slice_safe((x, y), {"task_name": "t"}, PAIR_TASK, {}, False, False)


def test_a_populated_pair_is_measured():
    """`not x_schema.names()` and `... == 0` both survived: with a populated X
    they are false either way, and no test sent a pair at all."""
    records = _pair_records(
        pl.LazyFrame({"a": [1.0, 2.0, 3.0]}), pl.Series("y", [2.0, 4.0, 6.0])
    )

    assert len(records) == 1, records
    assert records[0]["metric"] == "correlation_bounds", records[0]


@pytest.mark.parametrize(
    "x,y,label",
    [
        (
            pl.LazyFrame({"a": [1.0, 2.0]}),
            pl.Series("y", [], dtype=pl.Float64),
            "predictors without a target",
        ),
        (
            pl.LazyFrame({"a": []}, schema={"a": pl.Float64}),
            pl.Series("y", [1.0, 2.0]),
            "a target without predictors",
        ),
    ],
)
def test_a_pair_missing_either_side_is_skipped(x, y, label: str):
    """`or y_series.is_empty()` as `and` needs the predictors empty *too*, so a
    target with no values is correlated against predictors that do have them."""
    assert _pair_records(x, y) == [], label


def test_progress_reports_an_unknown_total():
    """`on_progress(processed_slices_count, -1)`.

    Slices arrive from an iterator, so how many there are is not known until it
    is exhausted; -1 is the agreed signal for that, and a progress bar reading
    +1 would draw a total of one slice for every run. Nothing asserted the
    argument, so negating it changed nothing.
    """
    task = AnalysisTask(name="t", dataset="d", scope="table", checks=["row_count"])
    slices = [
        (pl.LazyFrame({"id": [1, 2]}), {"task_name": "t"}),
        (pl.LazyFrame({"id": [3]}), {"task_name": "t"}),
    ]
    seen: list[tuple[int, int]] = []

    list(
        yield_analysis_task_results(
            task,
            iter(slices),
            on_progress=lambda done, total: seen.append((done, total)),
        )
    )

    assert seen == [(1, -1), (2, -1)], seen


def test_a_task_with_references_and_no_cache_does_not_reach_for_one():
    """`if task_config.references and data_sources_cache:`.

    As `or`, a task that declares references while no source cache was passed
    still enters the block and subscripts `None`. Both operands have to be
    true, and no test supplied one without the other.
    """
    task = AnalysisTask(
        name="t",
        dataset="d",
        scope="table",
        checks=["row_count"],
        references={"other": "some_source"},
    )
    slices = [(pl.LazyFrame({"id": [1, 2]}), {"task_name": "t"})]

    records = list(
        yield_analysis_task_results(task, iter(slices), data_sources_cache=None)
    )

    assert len(records) == 1, records
    assert records[0]["metric"] == "row_count", records[0]


def test_the_readability_probe_runs_only_for_a_slice_that_looks_empty(monkeypatch):
    """`if is_slice_empty and isinstance(data_slice, pl.LazyFrame):`.

    `warn_if_empty_slice_is_actually_unreadable` exists to tell a truncated CSV
    apart from a genuinely empty one, and it does that by collecting the frame
    for real -- the fast `select(pl.len())` path never parses fields. Turning
    the `and` into `or` runs that collect on *every* LazyFrame slice, empty or
    not, which materialises the whole dataset once per slice and produces
    identical output. Nothing that asserts on results can see it, so the count
    of calls is the assertion.
    """
    calls: list[str] = []
    monkeypatch.setattr(
        "heldtospec.evaluator.warn_if_empty_slice_is_actually_unreadable",
        lambda frame, task: calls.append(task),
    )
    task = AnalysisTask(name="t", dataset="d", scope="table", checks=["row_count"])

    _process_slice_safe(
        pl.LazyFrame({"id": [1, 2]}), {"task_name": "t"}, task, {}, False, False
    )
    assert calls == [], "a populated slice was collected to check whether it is empty"

    _process_slice_safe(
        pl.LazyFrame({"id": []}, schema={"id": pl.Int64}),
        {"task_name": "t"},
        task,
        {},
        False,
        False,
    )
    assert calls == ["t"], "an empty slice was not checked for being unreadable"
