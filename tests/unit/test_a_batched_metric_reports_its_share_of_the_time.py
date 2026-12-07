"""`duration_ms` for a batched metric: the unit, and the share.

A batch runs many metrics in one polars pass, so there is one measured
elapsed time and no way to attribute it per metric. `_evaluate_batched_metrics`
divides it equally and puts the quotient on every row as `duration_ms`. Three
arithmetic operators decide what that number means, and all three survived
mutation:

    duration_total = (time.perf_counter() - start_time) * 1000
    duration_per_metric = duration_total / len(batch_items)

The reason they survived is the reason `test_a_task_result_reports_real_units`
gives for its own subject: **nothing looked at the numbers.** The existing
batch tests assert values, columns and metric names, which is the interesting
part of batching and leaves the timing free. And a batch of three tiny
expressions finishes in well under a millisecond, so the true answer and
several wrong ones are all approximately zero -- a test written against a real
clock would pass against the mutants it was written to catch.

That sibling file covers `PipelineExecutor._run_single_task`, whose units are
`duration_seconds` and `memory_delta_mb`. This is a different module reporting
a different unit for a different scope, and reaching one did not reach the
other -- the same shape as three near-identical divisions in
`cross_table/integrity.py`, where testing two left the third untouched twice.

So the clock is supplied rather than observed. `time.perf_counter` is patched
to a fixed pair of readings, which makes the elapsed time exactly 250
milliseconds and the expected share exactly 250/n. Every mutant then produces
a number that is not merely different but differently *shaped*: adding instead
of subtracting yields the sum of two clock readings, dividing by a thousand
instead of multiplying yields a quarter of a microsecond, and multiplying by
the batch size instead of dividing gives every metric more time than the batch
took.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec import evaluation_strategies
from heldtospec.evaluation_strategies import _evaluate_batched_metrics

#: Two readings a quarter of a second apart. The first is large so that adding
#: the two instead of subtracting them is unmistakable rather than merely
#: slightly wrong.
CLOCK_START = 1000.0
ELAPSED_SECONDS = 0.25
ELAPSED_MS = 250.0

FRAME = pl.DataFrame(
    {"col_a": [1.0, 2.0, 3.0, None], "col_b": ["x", "y", "z", "x"]}
).lazy()


def _items(count: int) -> list:
    """`count` batch items, each a real polars expression over the frame."""
    available = [
        ("col_a", "column_mean", pl.col("col_a").mean()),
        ("col_a", "null_count", pl.col("col_a").null_count()),
        ("col_b", "unique_count", pl.col("col_b").n_unique()),
        ("col_a", "column_min", pl.col("col_a").min()),
        ("col_a", "column_max", pl.col("col_a").max()),
    ]
    assert count <= len(available), "add another expression"
    return [
        (column, name, {}, expression, {"scope": "all"})
        for column, name, expression in available[:count]
    ]


@pytest.fixture
def frozen_clock(monkeypatch):
    """A `perf_counter` that advances exactly once, by `ELAPSED_SECONDS`.

    Supplied rather than observed: a batch of small expressions finishes in
    microseconds, so against a real clock the correct answer and several wrong
    ones are all indistinguishable from zero.
    """
    readings = iter([CLOCK_START, CLOCK_START + ELAPSED_SECONDS])
    monkeypatch.setattr(
        evaluation_strategies.time, "perf_counter", lambda: next(readings)
    )


class TestTheDurationOnEachRow:
    def test_it_is_the_elapsed_time_in_milliseconds_divided_by_the_batch(
        self, frozen_clock
    ):
        results = _evaluate_batched_metrics(FRAME, _items(5), "task")

        assert len(results) == 5
        for result in results:
            assert result["duration_ms"] == pytest.approx(ELAPSED_MS / 5)

    def test_a_batch_of_one_gets_the_whole_elapsed_time(self, frozen_clock):
        """The division has to be by the batch size, not by a constant: with
        one item the share is the whole of it."""
        results = _evaluate_batched_metrics(FRAME, _items(1), "task")

        assert results[0]["duration_ms"] == pytest.approx(ELAPSED_MS)

    def test_the_shares_add_up_to_the_time_the_batch_took(self, frozen_clock):
        """Stated as the property rather than the quotient, so it holds
        whatever the batch size."""
        results = _evaluate_batched_metrics(FRAME, _items(4), "task")

        assert sum(r["duration_ms"] for r in results) == pytest.approx(ELAPSED_MS)

    def test_no_metric_is_charged_more_than_the_batch_took(self, frozen_clock):
        """The direction a multiplication would break, said plainly: a metric
        cannot have taken longer than the pass that computed it."""
        results = _evaluate_batched_metrics(FRAME, _items(3), "task")

        for result in results:
            assert 0 < result["duration_ms"] <= ELAPSED_MS

    def test_the_unit_is_milliseconds_and_not_seconds(self, frozen_clock):
        """A quarter of a second is 250 of them, not 0.25 -- and the field is
        named `duration_ms` while its sibling in `pipeline_executor` is named
        `duration_seconds`, so the two are easy to transpose."""
        results = _evaluate_batched_metrics(FRAME, _items(1), "task")

        assert results[0]["duration_ms"] == pytest.approx(250.0)
        assert results[0]["duration_ms"] != pytest.approx(0.25)


class TestTheFixtureItself:
    def test_the_clock_really_advances_by_the_stated_amount(self, frozen_clock):
        """Non-vacuity: a fixture that returned one constant would make every
        assertion above read zero and several mutants pass."""
        first = evaluation_strategies.time.perf_counter()
        second = evaluation_strategies.time.perf_counter()

        assert second - first == pytest.approx(ELAPSED_SECONDS)

    def test_a_real_clock_would_not_discriminate(self):
        """Why the fixture exists, kept as an assertion so that removing it
        in favour of "just measure it" fails here first.

        Against the real clock this batch takes a few milliseconds at most:
        well under one on Linux, about 3 on a macOS CI runner. At that size
        scheduling noise is as large as the measurement, so the correct share
        and a wrong one cannot be told apart at any tolerance a test would use.
        """
        # The fastest of several: a cold first call on a loaded machine took
        # about 5 ms, which is scheduling, not the cost of the batch.
        fastest = min(
            _evaluate_batched_metrics(FRAME, _items(3), "task")[0]["duration_ms"]
            for _ in range(5)
        )

        assert fastest < 20.0


class TestTheRestOfTheRowIsUnaffected:
    """Guard against over-fixing: the timing change must not disturb what the
    batch is actually for."""

    def test_each_metric_keeps_its_own_value_and_column(self, frozen_clock):
        results = _evaluate_batched_metrics(FRAME, _items(3), "task")
        by_metric = {r["metric"]: r for r in results}

        assert by_metric["column_mean"]["value"] == 2.0
        assert by_metric["column_mean"]["column"] == "col_a"
        assert by_metric["null_count"]["value"] == 1
        assert by_metric["unique_count"]["column"] == "col_b"

    def test_an_empty_batch_is_still_no_work_and_no_division(self):
        """Zero items would divide by zero if it got that far, which is why
        the early return is there."""
        assert _evaluate_batched_metrics(FRAME, [], "task") == []
