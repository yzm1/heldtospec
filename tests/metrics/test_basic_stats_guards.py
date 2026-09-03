"""The guards in `basic_stats.py`, held one branch at a time.

Mutation testing named these rather than reading did. Against the module's own
tests plus every property sweep, 25 of 128 operator mutants survived, and they
were not scattered: they sat on the type guard each numeric metric opens with,
on the emptiness check each one closes with, and on the percentile bounds.

    if col_name not in schema or not schema[col_name].is_numeric():   # line 172
    if not mean_series.is_empty() and mean_series[0] is not None      # line 180
    if p < 0 or p > 100:                                              # line 389

Each survives because the existing tests exercise one side. A numeric column
present in the schema satisfies neither disjunct of the first, so `or` and
`and` agree; a non-empty series satisfies both conjuncts of the second, so they
agree there too. The mutant is only visible from the side nothing sends.

So this sends the other side: a string column into a numeric metric, an empty
column into one that must not index into nothing, and the exact percentile
bounds. Values are asserted, not absence of an exception -- a flipped guard
returns `None` or a number rather than raising, and `pytest.raises` would prove
nothing.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.metrics.basic_stats import ColumnPercentile
from heldtospec.registry import _REGISTRY

#: Every metric in this module that answers about a numeric column.
NUMERIC = [
    "column_mean",
    "column_stddev",
    "column_min",
    "column_max",
    "column_median",
    "column_sum",
]


@pytest.fixture(scope="module", autouse=True)
def _loaded() -> None:
    discover_and_load_all_metrics()


@pytest.mark.parametrize("name", NUMERIC)
def test_a_numeric_metric_declines_a_string_column(name: str):
    """The first half of `not in schema or not is_numeric()`.

    With `or` turned to `and`, a string column present in the schema no longer
    trips the guard and the metric tries to average text. Every existing test
    passes a numeric column, where both disjuncts are false and the two spellings
    agree.
    """
    outcome = _REGISTRY[name].callable(pl.LazyFrame({"col": ["a", "b", "c"]}))

    assert outcome.value is None, (
        f"'{name}' answered {outcome.value!r} for a column of strings instead "
        "of declining it"
    )
    assert outcome.error is None, (
        f"'{name}' reported an error for a string column; declining is not a "
        f"failure: {outcome.error!r}"
    )


@pytest.mark.parametrize("name", NUMERIC)
def test_a_numeric_metric_survives_an_empty_column(name: str):
    """The second half: `not series.is_empty() and series[0] is not None`.

    Turned to `or`, an empty series skips the emptiness check and indexes into
    nothing. Asserting only "no exception escapes" is not enough, because the
    registry converts one into `MetricResult.error` -- so the error has to be
    asserted absent, and the value asserted to be what it should.
    """
    empty = pl.LazyFrame({"col": []}, schema={"col": pl.Float64})

    outcome = _REGISTRY[name].callable(empty)

    assert outcome.error is None, (
        f"'{name}' errored on an empty column rather than reporting on it: "
        f"{outcome.error!r}"
    )
    # `column_sum` of nothing is 0.0; every other aggregate here is undefined.
    expected = 0.0 if name == "column_sum" else None
    assert outcome.value == expected, (
        f"'{name}' answered {outcome.value!r} for an empty column, expected "
        f"{expected!r}"
    )


@pytest.mark.parametrize("p,expected", [(0, 1.0), (100, 4.0), (50, 2.5)])
def test_a_percentile_accepts_its_own_bounds(p: int, expected: float):
    """`if p < 0 or p > 100` -- both comparisons are strict, and both edges are
    legal. `<` widened to `<=` rejects the 0th percentile; `>` widened to `>=`
    rejects the 100th. Neither shows up unless the bounds themselves are sent."""
    frame = pl.LazyFrame({"col": [1.0, 2.0, 3.0, 4.0]})

    assert ColumnPercentile()(frame, p=p).value == expected


@pytest.mark.parametrize("p", [-1, 101, -0.5, 100.5])
def test_a_percentile_refuses_what_is_outside_them(p: float):
    """The guard has to reject as well as accept, or `or` becoming `and` --
    which needs both conditions true and so never fires -- goes unnoticed."""
    frame = pl.LazyFrame({"col": [1.0, 2.0, 3.0, 4.0]})

    with pytest.raises(ValueError, match=r"\[0, 100\]"):
        ColumnPercentile()(frame, p=p)
