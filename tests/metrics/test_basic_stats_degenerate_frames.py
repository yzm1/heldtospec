"""The four frame shapes `basic_stats.py` guards against and nothing sent.

After the first round of guard tests the module scored 117 of 128 operator
mutants killed. The eleven that lived named their own cause: every one sat on a
branch reachable only from a frame shape no test builds.

    if not df.collect_schema().names():                 # a frame with no columns
    if non_null_count > 0:                              # a column that is all null
    if col_name not in schema or not ...is_numeric():   # a string column, in percentile
    if not col or _non_numeric(dtype):                  # expression(), called directly

The last is the batched path. `expression()` is what the evaluator uses when
metrics are batched into one Polars query, and it is a second implementation of
the same metric -- so a mutant there is a wrong answer that only appears under
batching. `test_batching_is_answer_preserving` compares batched against
unbatched, which catches a disagreement on the frames it uses; it does not
reach a dtype the expression is supposed to refuse.

Values are asserted throughout. A flipped guard here returns `None`, or an
expression instead of `None`, rather than raising.

Two mutants in this module survive and are equivalent. Both are argued rather
than assumed, in the shape `pyproject.toml` uses for `redaction.py`:

* `ColumnUniquenessPercentage`, line 126, `non_null_count > 0` widened to
  `>= 0`. Line 117 returns early when `non_null_count == 0`, so by 126 the
  condition is already known true and the two spellings cannot differ. The
  guard is defensive against a state an earlier return has excluded.

* `ColumnSum`, line 565, `not sum_series.is_empty() and sum_series[0] is not
  None` turned to `or`. `df.select(pl.col(x).sum())` yields exactly one row, so
  the first operand is always true and the expression reduces to its second;
  Polars sums an all-null numeric column to `0.0` rather than null, so the
  second is always true as well. Both spellings take the same branch for every
  dtype that reaches the line.

Checked, not assumed: applying each across eight frame shapes -- no columns,
five floats, one float, all null, empty, strings, null strings, one null and
one value -- produced byte-identical results including `error` and `details`.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.metrics.basic_stats import (
    ColumnMax,
    ColumnMean,
    ColumnMedian,
    ColumnMin,
    ColumnPercentile,
    ColumnStddev,
    ColumnSum,
)
from heldtospec.registry import _REGISTRY

#: Every metric here with a batched `expression()`. Listed rather than
#: hand-picked: the first version named four of six, and the two left out
#: (`ColumnStddev`, `ColumnMedian`) kept their guards unmutated.
BATCHABLE = [ColumnMean, ColumnMin, ColumnMax, ColumnSum, ColumnStddev, ColumnMedian]


@pytest.fixture(scope="module", autouse=True)
def _loaded() -> None:
    discover_and_load_all_metrics()


@pytest.mark.parametrize(
    "name,expected",
    [
        ("column_null_percentage", 0.0),
        ("row_count", 0),
        ("column_mean", None),
        # `DataExistsInSlice` has the same guard and was not being sent one.
        ("data_exists_in_slice", False),
    ],
)
def test_a_frame_with_no_columns_is_answered_not_indexed(name: str, expected):
    """`if not df.collect_schema().names()` -- without it, `names()[0]` on an
    empty list raises. A frame with no columns is what an empty projection
    produces."""
    outcome = _REGISTRY[name].callable(pl.LazyFrame())

    assert outcome.error is None, f"'{name}' errored on a frame with no columns"
    assert outcome.value == expected, f"'{name}' answered {outcome.value!r}"


@pytest.mark.parametrize(
    "name,expected",
    [
        ("column_null_percentage", 100.0),
        ("column_uniqueness_percentage", None),
        ("column_mean", None),
        ("column_sum", 0.0),
    ],
)
def test_a_column_that_is_entirely_null_is_answered(name: str, expected):
    """`if non_null_count > 0` and `if not series.is_empty() and series[0] is
    not None`. All-null is the shape that separates "no rows" from "no values",
    and both guards are only exercised by it -- a five-row float column has a
    non-null count and a non-None first element, so widening `>` to `>=` or
    turning `and` into `or` changes nothing."""
    all_null = pl.LazyFrame({"col": [None, None, None]}, schema={"col": pl.Float64})

    outcome = _REGISTRY[name].callable(all_null)

    assert outcome.error is None, f"'{name}' errored on an all-null column"
    assert outcome.value == expected, (
        f"'{name}' answered {outcome.value!r} for an all-null column, expected "
        f"{expected!r}"
    )


def test_length_stats_of_all_null_strings_is_undefined_not_zero():
    """`"avg": float(avg_len) if avg_len is not None else None`. Zero would say
    the strings are empty; they are absent, which is a different claim."""
    frame = pl.LazyFrame({"col": [None, None]}, schema={"col": pl.String})

    assert _REGISTRY["column_length_stats"].callable(frame).value is None


@pytest.mark.parametrize(
    "frame,label",
    [
        (pl.LazyFrame({"col": ["a", "b"]}), "a string column"),
        (
            pl.LazyFrame({"col": [None, None]}, schema={"col": pl.Float64}),
            "an all-null column",
        ),
    ],
)
def test_percentile_declines_what_it_cannot_rank(frame, label: str):
    """Percentile has its own copies of both guards, and the earlier tests
    reached neither: they went through the registry with a numeric column."""
    outcome = ColumnPercentile()(frame, p=50)

    assert outcome.value is None, label
    # The error matters more than the value here: both surviving mutants on
    # these guards returned `None` too, and announced themselves only by
    # setting `error` -- "`quantile` operation not supported" for the string
    # column, "float() argument must be..." for the all-null one. Declining is
    # not failing, so the error must be absent.
    assert outcome.error is None, f"{label}: {outcome.error!r}"


@pytest.mark.parametrize("metric", BATCHABLE)
def test_the_batched_expression_is_built_for_a_numeric_column(metric):
    """`expression()` is the second implementation, used when the evaluator
    batches metrics into one query. `if not col or _non_numeric(dtype)` with
    the `not` removed returns `None` for a perfectly good column, silently
    dropping the metric from the batch."""
    built = metric().expression("col", dtype=pl.Float64)

    assert isinstance(built, pl.Expr), (
        f"{metric.__name__}.expression() returned {built!r} for a numeric "
        "column instead of an expression to batch"
    )


@pytest.mark.parametrize("metric", BATCHABLE)
def test_the_batched_expression_refuses_a_non_numeric_column(metric):
    """The other side of the same guard, so neither spelling passes both."""
    assert metric().expression("col", dtype=pl.String) is None


def test_length_stats_reports_its_details_and_not_only_an_average():
    """`MetricResult.details` is a second answer, and nothing read it.

    `column_length_stats` returns the mean length as `value` and a
    `{min, max, avg, count}` dict as `details`. Mutating the `avg` entry of that
    dict survived every test in this module, because `value` is computed on its
    own line and is the only thing anyone asserted. `details` reaches the output
    renderers, so a wrong entry there is a wrong number shown to a user.
    """
    frame = pl.LazyFrame({"col": ["a", "bb", "cccc"]})

    outcome = _REGISTRY["column_length_stats"].callable(frame)

    assert outcome.value == pytest.approx(7 / 3)
    assert outcome.details == {
        "min": 1,
        "max": 4,
        "avg": pytest.approx(7 / 3),
        "count": 3,
    }


def test_length_stats_details_are_empty_for_a_column_with_no_strings():
    """The other return: `{min, max, avg, count}` all absent, count zero."""
    frame = pl.LazyFrame({"col": [None, None]}, schema={"col": pl.String})

    outcome = _REGISTRY["column_length_stats"].callable(frame)

    assert outcome.value is None
    assert outcome.details == {"min": None, "max": None, "avg": None, "count": 0}


def test_data_exists_in_slice_says_yes_when_data_exists():
    """Nothing asserted the affirmative case.

    `if not df.collect_schema().names(): return ...` with the `not` removed
    makes every frame look empty, and `data_exists_in_slice` answers 0 for five
    perfectly good rows. Every test that touched this metric sent it a
    *degenerate* frame and asserted the negative, so the mutant lived: the
    metric whose whole job is to say whether data is there was never asked
    about data that is there.
    """
    assert (
        _REGISTRY["data_exists_in_slice"]
        .callable(pl.LazyFrame({"col": [1.0, 2.0, 3.0]}))
        .value
        == 1
    )
    assert _REGISTRY["data_exists_in_slice"].callable(pl.LazyFrame()).value == 0
