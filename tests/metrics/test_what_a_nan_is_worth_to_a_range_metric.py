"""NaN, across the metrics in one file that all answer "is this acceptable".

`validity/ranges.py` holds four checks whose docstring already records that
they disagree on unit and direction by design -- percentages against counts,
`min:` against `max:` -- and freezes those differences deliberately, because
flipping one would move every threshold already written against it.

They also disagreed about NaN, and that one was not a design choice.

    frame            numeric_precision   range_check(0, 10)
    [1.0, 2.0, 3.0]  100.0               100.0
    [1.0, NaN, 3.0]  100.0    <-- wrong  66.67
    [NaN, NaN]       100.0    <-- wrong  0.0

`numeric_precision` called a column of pure NaN *perfectly precise*. Polars
evaluates `NaN == NaN` as True and reports `is_not_null()` as True for NaN, so
a NaN landed in the denominator and then passed the equality against its own
rounded self. A `min: 100` gate on that column passed on data that is entirely
garbage -- which is the day the gate existed for.

The two now agree on the same frames. That is the assertion this file is
built around: not "numeric_precision returns 66.67", which is a number a
future refactor can match by accident, but that the two metrics reach the
same verdict about the same degenerate column.

**Infinity is deliberately not treated the same way**, and the boundary is
worth stating because it looks inconsistent until you name it. `inf` is a
definite value whose rounding is well defined -- `inf == round(inf, 2)` is
true in the ordinary arithmetic sense, not by a comparison quirk -- so it is
precise, and it is `range_check` that has something to say about it. NaN is
not a value that rounds; its equality here was an artefact.
"""

from __future__ import annotations

import math

import polars as pl
import pytest

NAN = float("nan")
INF = float("inf")


@pytest.fixture(scope="module")
def metrics():
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import get_all_metadata

    discover_and_load_all_metrics()
    return get_all_metadata()


def _frame(values: list, dtype=pl.Float64) -> pl.LazyFrame:
    return pl.LazyFrame({"c": values}, schema={"c": dtype})


class TestWhatNaNIsWorth:
    def test_a_column_of_nan_is_not_perfectly_precise(self, metrics):
        """The defect. `min: 100` passed on a column holding nothing but
        NaN, because Polars says NaN equals itself and is not null."""
        result = metrics["numeric_precision"].callable(_frame([NAN, NAN]), decimals=2)

        assert result.value == 0.0

    def test_one_nan_among_good_values_costs_its_share(self, metrics):
        result = metrics["numeric_precision"].callable(
            _frame([1.0, NAN, 3.0]), decimals=2
        )

        assert result.value == pytest.approx(200 / 3)

    @pytest.mark.parametrize(
        "values", [[NAN, NAN], [1.0, NAN, 3.0]], ids=["all-nan", "one-nan"]
    )
    def test_the_two_siblings_agree_about_a_nan_column(self, metrics, values):
        """The assertion that matters, and the one a refactor cannot satisfy
        by accident. `range_check` and `numeric_precision` measure different
        properties, but on a column whose values are not numbers they must
        reach the same verdict -- they are in the same file, applied to the
        same slice, and read by the same person deciding a threshold."""
        precision = metrics["numeric_precision"].callable(_frame(values), decimals=2)
        in_range = metrics["range_check"].callable(_frame(values), min=0.0, max=10.0)

        assert precision.value == pytest.approx(in_range.value)

    def test_and_they_agree_on_a_clean_column_too(self, metrics):
        """Non-vacuity for the pair above: agreement on NaN is not agreement
        by both returning the same constant."""
        clean = _frame([1.0, 2.0, 3.0])

        assert metrics["numeric_precision"].callable(clean, decimals=2).value == 100.0
        assert metrics["range_check"].callable(clean, min=0.0, max=10.0).value == 100.0

    def test_the_two_still_measure_different_things(self, metrics):
        """The stronger non-vacuity. If the previous tests passed because the
        two metrics had become the same function, this fails."""
        frame = _frame([1.234, 2.0])

        assert metrics["numeric_precision"].callable(frame, decimals=2).value == 50.0
        assert metrics["range_check"].callable(frame, min=0.0, max=10.0).value == 100.0


class TestWhereInfinityDiffersFromNaN:
    def test_infinity_is_precise(self, metrics):
        """Deliberate. `inf` rounds to `inf` in the ordinary sense rather
        than by a comparison artefact, so it is not a precision problem."""
        result = metrics["numeric_precision"].callable(
            _frame([1.0, INF, 3.0]), decimals=2
        )

        assert result.value == 100.0

    def test_but_it_is_out_of_range(self, metrics):
        """Which metric answers for infinity: the one about bounds. Stated
        so the asymmetry above reads as a division of labour rather than an
        oversight."""
        result = metrics["range_check"].callable(
            _frame([1.0, INF, 3.0]), min=0.0, max=10.0
        )

        assert result.value == pytest.approx(200 / 3)


class TestThePrecisionItActuallyMeasures:
    def test_a_value_inside_the_decimal_limit_counts(self, metrics):
        result = metrics["numeric_precision"].callable(_frame([1.5, 2.25]), decimals=2)

        assert result.value == 100.0

    def test_a_value_outside_it_does_not(self, metrics):
        result = metrics["numeric_precision"].callable(_frame([1.234, 2.0]), decimals=2)

        assert result.value == 50.0

    def test_raising_the_limit_admits_it(self, metrics):
        """Non-vacuity for the test above: 1.234 fails at two decimals
        because of the limit, not because of something about the value."""
        result = metrics["numeric_precision"].callable(_frame([1.234, 2.0]), decimals=3)

        assert result.value == 100.0

    def test_an_integer_column_is_precise_at_any_limit(self, metrics):
        """`is_not_nan()` has to be legal on an integer column -- the guard
        added for NaN must not refuse the dtype that can never hold one."""
        result = metrics["numeric_precision"].callable(
            _frame([1, 2, 3], dtype=pl.Int64), decimals=2
        )

        assert result.value == 100.0

    def test_nulls_are_skipped_not_counted_against(self, metrics):
        """The documented contract, and the line NaN now sits on the other
        side of: a null is absent, a NaN is present and wrong."""
        result = metrics["numeric_precision"].callable(
            _frame([1.0, None, 2.0]), decimals=2
        )

        assert result.value == 100.0
        assert result.details["total_count"] == 2

    def test_a_column_with_nothing_to_measure_is_refused(self, metrics):
        """A percentage over an empty denominator is undefined, and 100.0
        would pass a `min: 100` gate on nothing."""
        result = metrics["numeric_precision"].callable(_frame([None, None]), decimals=2)

        assert result.value is None
        assert result.error is not None

    def test_a_non_numeric_column_returns_none_without_failing_the_run(self, metrics):
        """At `scope: each_column` this metric meets text columns as a
        matter of course, so the answer is a soft None rather than an error."""
        result = metrics["numeric_precision"].callable(
            pl.LazyFrame({"c": ["a", "b"]}), decimals=2
        )

        assert result.value is None
        assert result.error is None


def test_nan_really_does_equal_itself_in_polars(metrics):
    """The premise of the whole file, pinned rather than assumed.

    In IEEE arithmetic `NaN == NaN` is false, and every reader who knows that
    will read the original code as already correct. Polars does not follow
    IEEE here, which is exactly why the defect was invisible.
    """
    frame = _frame([NAN])

    assert frame.select(pl.col("c") == pl.col("c")).collect().item() is True
    assert frame.select(pl.col("c").is_not_null()).collect().item() is True
    assert math.isnan(frame.collect().item())
