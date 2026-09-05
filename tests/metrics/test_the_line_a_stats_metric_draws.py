"""Where each configurable number actually draws its line.

`outlier_count`, `percentile_bounds` and `correlation_bounds` all take a
number from the user and compare a measurement against it. That number is the
whole interface: `threshold: 3.0` is a promise about which rows get counted,
`max_value: 0.85` about which runs go red.

Mutation left every one of those comparisons free. Twelve survivors in this
module were a `<` widened to `<=` or a `>` to `>=`, plus the arithmetic that
computes what is being compared -- and none of them changed a single existing
assertion. The suite asks whether a metric fires; it does not ask *at what
value* it starts firing, and those are different questions. The second one is
the one a user configures.

**The construction.** Each metric publishes what it measured in `details` --
`q1`/`q3`/`iqr`, `mean`/`std`, `actual_value`, `correlation`. None of those
depends on the threshold, so the threshold can be *chosen* to land exactly on
a real data point: measure once to learn the value, then configure the bound
to be precisely it. That is the only input where `>` and `>=` disagree, it
needs no hand-picked dataset that happens to divide evenly, and it is exactly
the case a user meets when they set `max: 0.85` and their number comes back
`0.85`.

Reading the published statistics also makes the expected counts independent
of the code's own arithmetic: the test recomputes the bounds from `q1` and
`q3`, so a metric that built them differently disagrees with the test rather
than with itself.

**The answer these metrics give.** All three are exclusive: a value sitting
exactly on its bound is inside it. `outlier_count` counts rows *beyond* the
whisker, `percentile_bounds` and `correlation_bounds` ask whether a value has
*left* the range. That reading matches the documented rule for each, and it is
the one an operator assumes when they write a limit down.

**Four survivors in this module are equivalent and are left alive**, argued
here rather than forced:

* `q1 is None or q3 is None` in `outlier_count`. Both quantiles come from one
  aggregation over one column, and a column that yields a null quantile
  yields null for every quantile -- checked across empty, all-null, single-row
  and all-NaN columns, where the two are always null together. An `and` here
  cannot behave differently.
* `if p > 0` in `column_entropy`. The probabilities come from `value_counts`
  divided by their own total, so every one is at least `1 / total` and none
  can be zero. `>=` admits a case that does not arise.
* `normalize and n_unique > 1`, also in `column_entropy`. With one distinct
  value the entropy is already `0.0` (`-1 * ln(1)`), and the normalising
  branch divides it by a guarded zero and returns `0.0` as well. Both
  readings give the same number.
* `max_entropy > 0` in the same expression, reached only where
  `n_unique > 1`, so `ln(n_unique)` is at least `ln(2)`.

A fifth, `is_numeric = a.is_numeric() and b.is_numeric()` in the PSI metric,
is equivalent because the guard fourteen lines above already returns when the
two differ -- so at that point they are known equal and `and` and `or` agree.
"""

from __future__ import annotations

import math

import polars as pl
import pytest

from heldtospec.metrics.stats import (
    column_kurtosis,
    column_skewness,
    correlation_bounds,
    outlier_count,
    percentile_bounds,
)

#: One clear outlier against eight ordinary values, so the quartiles are
#: nowhere near it and the threshold does all the work.
SKEWED = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 100.0]
OUTLIER = 100.0


def _frame(values: list[float]) -> pl.LazyFrame:
    return pl.LazyFrame({"v": values})


class TestTheIQRWhisker:
    """`q1 - k*IQR` and `q3 + k*IQR`, and what "beyond" means."""

    def test_the_quartiles_are_published(self):
        """Guard: every assertion below is built from these."""
        details = outlier_count(_frame(SKEWED)).details

        assert details["q1"] == 3.0
        assert details["q3"] == 7.0
        assert details["iqr"] == 4.0
        assert details["threshold_used"] == 1.5

    def test_the_count_matches_the_bounds_recomputed_independently(self):
        """The arithmetic, checked against a second derivation of it.

        `iqr` is `q3 - q1` and the whisker is `k` of them past each quartile.
        A metric that added where it should subtract, or divided where it
        should multiply, still reports a plausible count -- just not this one.
        """
        result = outlier_count(_frame(SKEWED), threshold=1.5)
        q1, q3 = result.details["q1"], result.details["q3"]
        lower, upper = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)

        assert result.value == sum(1 for v in SKEWED if v < lower or v > upper)
        assert result.value == 1, "the fixture must contain exactly one outlier"

    def test_a_value_exactly_on_the_whisker_is_not_an_outlier(self):
        """The threshold is chosen to put `100.0` precisely on the upper
        whisker: `k = (100 - q3) / IQR`. The quartiles do not depend on `k`,
        so this lands on the boundary exactly rather than approximately."""
        details = outlier_count(_frame(SKEWED)).details
        exact = (OUTLIER - details["q3"]) / details["iqr"]

        result = outlier_count(_frame(SKEWED), threshold=exact)

        assert result.value == 0
        assert result.details["threshold_used"] == exact

    def test_and_a_hair_inside_the_threshold_catches_it(self):
        """Non-vacuity: the test above must be measuring the boundary, not a
        threshold so wide that nothing could ever be an outlier."""
        details = outlier_count(_frame(SKEWED)).details
        exact = (OUTLIER - details["q3"]) / details["iqr"]

        assert outlier_count(_frame(SKEWED), threshold=exact * 0.999).value == 1

    def test_the_whisker_is_two_sided(self):
        """A value far below `q1` is an outlier too. The lower bound has its
        own subtraction, and one direction passing says nothing about the
        other."""
        values = [*SKEWED, -100.0]

        assert outlier_count(_frame(values)).value == 2


class TestTheZScoreLimit:
    """`|value - mean| > k * stddev`, and the same question about `>`."""

    def test_the_mean_and_deviation_are_published(self):
        details = outlier_count(_frame(SKEWED), method="zscore").details

        assert details["mean"] == pytest.approx(sum(SKEWED) / len(SKEWED))
        assert details["std"] > 0
        assert details["threshold_used"] == 3.0, (
            "the Z-score default is 3.0, not the IQR default of 1.5"
        )

    def test_a_value_exactly_at_the_limit_is_not_an_outlier(self):
        details = outlier_count(_frame(SKEWED), method="zscore").details
        exact = abs(OUTLIER - details["mean"]) / details["std"]

        assert (
            outlier_count(_frame(SKEWED), method="zscore", threshold=exact).value == 0
        )

    def test_and_a_hair_inside_it_catches_it(self):
        details = outlier_count(_frame(SKEWED), method="zscore").details
        exact = abs(OUTLIER - details["mean"]) / details["std"]

        result = outlier_count(_frame(SKEWED), method="zscore", threshold=exact * 0.999)

        assert result.value == 1

    def test_the_count_matches_the_limit_recomputed_independently(self):
        result = outlier_count(_frame(SKEWED), method="zscore", threshold=2.0)
        mean, std = result.details["mean"], result.details["std"]

        assert result.value == sum(1 for v in SKEWED if abs(v - mean) > 2.0 * std)


class TestAColumnWithNoSpreadToSpeakOf:
    """A standard deviation needs two values, and may still be zero.

    Both cases return "no outliers" rather than raising, and the guard that
    does it is a chain of alternatives: `mean is None or std is None or std ==
    0`. Only the all-null case was tested, where every clause is true at once
    and turning any `or` into an `and` changes nothing.
    """

    def test_one_row_has_no_deviation_and_no_outliers(self):
        """Polars returns a mean and a null deviation here -- exactly one
        clause of the guard holds, which is the case an `and` would miss."""
        result = outlier_count(_frame([5.0]), method="zscore")

        assert result.value == 0
        assert result.error is None

    def test_a_constant_column_has_a_deviation_of_zero(self):
        result = outlier_count(_frame([5.0] * 20), method="zscore")

        assert result.value == 0
        assert result.error is None

    def test_an_empty_column_is_zero_not_an_error(self):
        empty = pl.LazyFrame({"v": []}, schema={"v": pl.Float64})

        assert outlier_count(empty, method="zscore").value == 0
        assert outlier_count(empty, method="iqr").value == 0

    def test_a_constant_column_still_answers_for_iqr(self):
        """A collapsed IQR puts both whiskers on the value itself; nothing is
        strictly outside them."""
        result = outlier_count(_frame([5.0] * 20), method="iqr")

        assert result.value == 0
        assert result.details["iqr"] == 0.0


class TestWhichPercentileWasAskedFor:
    """The parameter accepts both `0.95` and `95`, which needs care.

    Numbers above 1 are read as percentages and divided by 100. That makes
    `1.0` the single ambiguous input in the whole range -- and it is resolved
    the way a quantile function resolves it, as the *hundredth* percentile.
    Widening the comparison to `>=` would send `1.0` down the percentage
    branch and return the *first* percentile instead: the smallest value in
    the column where the largest was asked for, with no error.
    """

    #: 0 to 100 inclusive, so the p-th percentile is p.
    RAMP = [float(i) for i in range(101)]

    def test_a_fraction_is_taken_as_a_quantile(self):
        assert percentile_bounds(_frame(self.RAMP), percentile=0.95).details == {
            "actual_value": 95.0
        }

    def test_a_percentage_means_the_same_thing(self):
        assert percentile_bounds(_frame(self.RAMP), percentile=95.0).details == {
            "actual_value": 95.0
        }

    def test_one_point_zero_is_the_top_of_the_column(self):
        result = percentile_bounds(_frame(self.RAMP), percentile=1.0)

        assert result.details["actual_value"] == 100.0, (
            "1.0 is the hundredth percentile, not the first"
        )

    def test_and_the_first_percentile_is_something_else_entirely(self):
        """Non-vacuity: the two readings of `1.0` must be distinguishable."""
        assert percentile_bounds(_frame(self.RAMP), percentile=0.01).details == {
            "actual_value": 1.0
        }

    def test_one_hundred_is_accepted(self):
        """The last value of the percentage range, and the boundary of the
        guard that rejects everything past it."""
        result = percentile_bounds(_frame(self.RAMP), percentile=100.0)

        assert result.error is None
        assert result.details["actual_value"] == 100.0

    def test_past_one_hundred_is_refused(self):
        result = percentile_bounds(_frame(self.RAMP), percentile=101.0)

        assert result.value is None
        assert "between 0 and 100" in result.error


class TestWhetherAPercentileIsInsideItsBounds:
    """1.0 means inside, 0.0 means outside -- the reverse of the other 1.0/0.0
    metric in this module, which is why the direction is asserted explicitly
    rather than left to read as "true"."""

    RAMP = [float(i) for i in range(101)]

    def _measured(self) -> float:
        return percentile_bounds(_frame(self.RAMP), percentile=0.5).details[
            "actual_value"
        ]

    def test_a_value_exactly_at_the_minimum_is_inside(self):
        value = self._measured()

        result = percentile_bounds(_frame(self.RAMP), percentile=0.5, min_value=value)

        assert result.value == 1.0

    def test_a_value_exactly_at_the_maximum_is_inside(self):
        value = self._measured()

        result = percentile_bounds(_frame(self.RAMP), percentile=0.5, max_value=value)

        assert result.value == 1.0

    def test_a_minimum_a_hair_above_it_is_not(self):
        value = self._measured()

        result = percentile_bounds(
            _frame(self.RAMP), percentile=0.5, min_value=value + 0.001
        )

        assert result.value == 0.0

    def test_a_maximum_a_hair_below_it_is_not(self):
        value = self._measured()

        result = percentile_bounds(
            _frame(self.RAMP), percentile=0.5, max_value=value - 0.001
        )

        assert result.value == 0.0

    def test_both_bounds_are_checked_not_just_the_first(self):
        """A range where the value clears the minimum and fails the maximum."""
        value = self._measured()

        result = percentile_bounds(
            _frame(self.RAMP),
            percentile=0.5,
            min_value=value - 10.0,
            max_value=value - 1.0,
        )

        assert result.value == 0.0


class TestWhetherACorrelationIsInsideItsBounds:
    """Same shape, same 1.0-is-good scale, its own pair of comparisons."""

    PAIRED = {"a": [1.0, 2.0, 3.0, 4.0, 5.0], "b": [2.0, 4.0, 5.0, 4.0, 5.0]}

    def _measured(self) -> float:
        return correlation_bounds(pl.LazyFrame(self.PAIRED)).details["correlation"]

    def test_the_correlation_is_published(self):
        """Guard: a degenerate pair would make every bound below trivial."""
        measured = self._measured()

        assert 0.0 < measured < 1.0

    def test_exactly_at_the_minimum_is_inside(self):
        result = correlation_bounds(
            pl.LazyFrame(self.PAIRED), min_correlation=self._measured()
        )

        assert result.value == 1.0

    def test_exactly_at_the_maximum_is_inside(self):
        result = correlation_bounds(
            pl.LazyFrame(self.PAIRED), max_correlation=self._measured()
        )

        assert result.value == 1.0

    def test_a_minimum_just_above_it_is_not(self):
        result = correlation_bounds(
            pl.LazyFrame(self.PAIRED), min_correlation=self._measured() + 1e-6
        )

        assert result.value == 0.0

    def test_a_maximum_just_below_it_is_not(self):
        result = correlation_bounds(
            pl.LazyFrame(self.PAIRED), max_correlation=self._measured() - 1e-6
        )

        assert result.value == 0.0

    def test_one_non_numeric_column_is_refused(self):
        """Both columns have to be numeric, and the guard is a conjunction:
        only the both-are-strings case was tested, where either half of it
        would do. A string column silently correlated against a numeric one
        is a number with no meaning."""
        mixed = pl.LazyFrame({"a": [1.0, 2.0, 3.0], "b": ["x", "y", "z"]})

        result = correlation_bounds(mixed)

        assert result.value is None
        assert "numeric" in result.error

    def test_the_other_way_round_too(self):
        mixed = pl.LazyFrame({"a": ["x", "y", "z"], "b": [1.0, 2.0, 3.0]})

        assert correlation_bounds(mixed).value is None


class TestAColumnThatCannotSupportTheStatistic:
    """Skewness and kurtosis of a column that never moves.

    Polars returns NaN rather than null here, and NaN passes every threshold
    comparison silently -- `column_skewness: {max: 2}` succeeded on every
    constant column. The guard that catches it is `x is None or isnan(x)`, and
    only the `None` half was exercised: turning the `or` into an `and` returns
    the NaN again, restoring exactly the bug the guard was written for.
    """

    @pytest.mark.parametrize("metric", [column_skewness, column_kurtosis])
    def test_a_constant_column_is_an_error_not_a_number(self, metric):
        result = metric(_frame([5.0] * 20))

        assert result.value is None, (
            "a NaN reported as a value passes every threshold rule silently"
        )
        assert "insufficient data" in result.error

    @pytest.mark.parametrize("metric", [column_skewness, column_kurtosis])
    def test_a_column_that_does_move_still_answers(self, metric):
        """Guard against over-fixing."""
        result = metric(_frame([1.0, 2.0, 3.0, 10.0, 50.0]))

        assert result.error is None
        assert isinstance(result.value, float)


class TestAValueThatIsNotAFiniteNumber:
    """A single NaN made the Z-score method report no outliers at all.

    Every comparison against a NaN limit is False, and nothing exceeds an
    infinite one. So the filter matched nothing and the metric returned `0` --
    not a NaN, not an error, a clean-looking zero on the dirtiest data. An
    `outlier_count: {max: 5}` rule passed for exactly the columns it exists to
    catch. The guard above it stops at `std == 0`, which neither NaN nor
    infinity is.

    Three different columns get there. A NaN makes both statistics NaN; an
    infinity makes the mean infinite and the deviation NaN; and two values at
    opposite ends of the float range leave the mean *finite* and only the
    deviation infinite. That last one is why the check reads `isfinite` on
    both statistics joined by `or`: it is the only one of the three where one
    half of the condition is false, so it is the only column that
    distinguishes the `or` from an `and`. It is also the only one an `isnan`
    check would have missed entirely.

    `column_skewness` and `column_kurtosis` in this same module already refuse
    to report a NaN, with comments explaining why. This is the third instance
    of that failure and it now answers the way they do.
    """

    #: Two values a Z-score of 2.0 must flag against thirty flat ones.
    WITH_OUTLIERS = [10.0] * 30 + [1000.0, 2000.0]

    def test_the_clean_column_finds_them(self):
        """Guard: without this the NaN case below proves nothing."""
        result = outlier_count(
            _frame(self.WITH_OUTLIERS), method="zscore", threshold=2.0
        )

        assert result.value == 2

    @pytest.mark.parametrize(
        ("label", "values"),
        [
            ("a NaN", [*WITH_OUTLIERS, float("nan")]),
            ("an infinity", [*WITH_OUTLIERS, float("inf")]),
            ("both ends of the float range", [1e308, -1e308, 1.0]),
        ],
        ids=["nan", "infinity", "float extremes"],
    )
    def test_it_no_longer_reports_a_confident_zero(self, label, values):
        result = outlier_count(_frame(values), method="zscore", threshold=2.0)

        assert result.value != 0, (
            f"{label} in the column made every comparison False and the count "
            f"came back zero"
        )
        assert result.value is None
        assert "non-finite" in result.error

    @staticmethod
    def _finiteness(values: list[float]) -> tuple[bool, bool]:
        row = (
            pl.LazyFrame({"v": values})
            .select([pl.col("v").mean().alias("m"), pl.col("v").std().alias("s")])
            .collect()
        )
        return math.isfinite(row.item(0, "m")), math.isfinite(row.item(0, "s"))

    def test_one_of_the_three_leaves_the_mean_perfectly_finite(self):
        """Non-vacuity, and the reason the guard is an `or`.

        A NaN and an infinity both take the mean down with them, so a check on
        the deviation alone would catch those two and a check on the mean
        alone would as well. The float-extremes column is the one that
        separates them: its mean is an ordinary number and only its deviation
        overflows, so it is the single input where the two halves of the
        condition disagree.
        """
        assert self._finiteness([1e308, -1e308, 1.0]) == (True, False)

    def test_and_the_other_two_take_both_statistics_with_them(self):
        assert self._finiteness([*self.WITH_OUTLIERS, float("nan")]) == (False, False)
        assert self._finiteness([*self.WITH_OUTLIERS, float("inf")]) == (False, False)

    def test_the_message_says_what_to_do_about_it(self):
        result = outlier_count(_frame([1.0, 2.0, float("nan")]), method="zscore")

        assert "v" in result.error, "the column has to be named"
        assert "iqr" in result.error, "the method that still works is named"

    def test_the_iqr_method_is_unaffected(self):
        """It compares against quantiles, which polars leaves finite. Stated
        here so the fix above is known not to have been applied too widely."""
        result = outlier_count(
            _frame([*self.WITH_OUTLIERS, float("nan")]), method="iqr"
        )

        assert result.error is None
        assert result.value >= 2

    def test_an_ordinary_column_still_answers(self):
        """Guard against over-fixing: no NaN, no error."""
        result = outlier_count(_frame(SKEWED), method="zscore", threshold=2.0)

        assert result.error is None
        assert result.value == 1
