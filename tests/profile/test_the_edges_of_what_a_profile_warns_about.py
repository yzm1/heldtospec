"""The boundaries of the profiler's warnings.

A profile is not a verdict, which is why it is easy to under-test, and it is
upstream of every verdict anyway: people read a profile to decide what
thresholds to write. A warning that fires slightly too often teaches its
reader to ignore it, and one that stays silent where it should speak leaves a
threshold unwritten. Both are silent in the sense that matters -- the run
exits 0 either way.

`insights.py` measured 20 of 25 against the whole of `tests/profile/`, and
all five survivors sit at the arithmetic:

    line 38  `col.total_count > 0`            widened to `>=`
    line 48  `abs(stats.mean - stats.median)` flipped to `+`
    line 55  `gap / abs(mean) > 1.0`          `/` flipped to `*`, `>` widened
    line 65  `non_null > 0`                   widened to `>=`

Each is covered below with the pair of inputs that separates the two
answers. The skew fixtures are the ones worth reading twice: a mean and
median that are *both positive and unequal* is the only shape where
subtracting and adding disagree, and where dividing and multiplying
disagree. Symmetric values, or a median of zero, make the mutant and the
original agree and the test hold nothing -- which is how these survived a
suite that already had a file named `test_warning_boundaries.py`.
"""

from __future__ import annotations

from heldtospec.profile.insights import _analyze_column, generate_insights
from heldtospec.profile.models import ColumnProfile, NumericStats, TableProfile

SKEW_WARNING = "Highly skewed distribution (mean vs median)"
KEY_WARNING = "Unique column (candidate key)"


def _stats(mean: float, median: float, zeros: int = 0) -> NumericStats:
    return NumericStats(
        min=0.0,
        max=10.0,
        mean=mean,
        std=1.0,
        q25=1.0,
        median=median,
        q75=9.0,
        zeros=zeros,
        negatives=0,
    )


def _column(**overrides) -> ColumnProfile:
    fields = {
        "name": "c",
        "dtype": "Int64",
        "total_count": 10,
        "null_count": 0,
        "null_pct": 0.0,
    }
    fields.update(overrides)
    column = ColumnProfile(**fields)
    _analyze_column(column)
    return column


class TestWhenADistributionCountsAsSkewed:
    """`abs(mean - median) / abs(mean) > 1.0`, one clause at a time."""

    def test_a_modest_gap_is_not_skew(self):
        """mean 10, median 6: the gap is 4, the ratio 0.4.

        Both positive and unequal on purpose. Adding instead of subtracting
        gives 16 and a ratio of 1.6, and multiplying instead of dividing
        gives 40 -- so this single fixture separates the original from two
        different mutants, which symmetric values could not."""
        assert SKEW_WARNING not in _column(numeric_stats=_stats(10.0, 6.0)).warnings

    def test_a_gap_larger_than_the_mean_is_skew(self):
        """Non-vacuity for the test above: the warning does fire, so its
        absence there is the threshold working rather than the check being
        dead."""
        assert SKEW_WARNING in _column(numeric_stats=_stats(10.0, -1.0)).warnings

    def test_a_gap_exactly_equal_to_the_mean_is_not(self):
        """mean 10, median 0: the ratio is exactly 1.0. The comparison is
        strict, so equality is not skew -- and a reader who sees the warning
        at exactly the threshold cannot tell where the threshold is."""
        assert SKEW_WARNING not in _column(numeric_stats=_stats(10.0, 0.0)).warnings

    def test_a_zero_mean_with_a_gap_is_skew(self):
        """The branch that exists because dividing by the mean cannot: a
        zero mean is not evidence of symmetry."""
        assert SKEW_WARNING in _column(numeric_stats=_stats(0.0, 3.0)).warnings

    def test_a_zero_mean_with_no_gap_is_not(self):
        assert SKEW_WARNING not in _column(numeric_stats=_stats(0.0, 0.0)).warnings

    def test_a_negative_mean_is_measured_by_its_magnitude(self):
        """`abs(mean)` in the denominator: mean -10, median -6 is the same
        distribution as mean 10, median 6 reflected, and must read the
        same. Dividing by a negative would invert the comparison."""
        assert SKEW_WARNING not in _column(numeric_stats=_stats(-10.0, -6.0)).warnings


class TestWhenAColumnIsMostlyZeros:
    def test_a_column_of_all_nulls_is_not_divided_by_zero(self):
        """`non_null > 0` guards the division. Widened to `>=`, an all-null
        column raises ZeroDivisionError out of a profiler -- which is a
        crash where the answer was 'nothing to report'."""
        column = _column(
            total_count=10,
            null_count=10,
            null_pct=100.0,
            distinct_count=1,
            numeric_stats=_stats(0.0, 0.0),
        )

        assert "Column is completely empty" in column.warnings
        assert not any("zero percentage" in w for w in column.warnings)

    def test_half_zeros_is_not_yet_a_high_zero_percentage(self):
        column = _column(numeric_stats=_stats(5.0, 5.0, zeros=5))

        assert not any("zero percentage" in w for w in column.warnings)

    def test_more_than_half_is(self):
        column = _column(numeric_stats=_stats(5.0, 5.0, zeros=6))

        assert "High zero percentage: 60.0%" in column.warnings


class TestWhenAColumnLooksLikeAKey:
    def test_a_column_with_no_rows_is_not_a_candidate_key(self):
        """`total_count > 0` is what stops an empty column, whose distinct
        count trivially equals its total, being offered as a primary key."""
        assert (
            KEY_WARNING
            not in _column(total_count=0, null_count=0, distinct_count=0).warnings
        )

    def test_a_column_whose_values_are_all_distinct_is(self):
        """Non-vacuity: the warning fires when there is something to key
        on."""
        assert KEY_WARNING in _column(total_count=10, distinct_count=10).warnings

    def test_a_column_with_nulls_is_not_offered_as_a_key(self):
        assert (
            KEY_WARNING
            not in _column(
                total_count=10, null_count=1, null_pct=10.0, distinct_count=10
            ).warnings
        )


class TestTheTableLevelShortCircuit:
    def test_an_empty_table_reports_that_and_stops(self):
        """The columns are not analysed at all, which is why the
        `total_count > 0` guard above is a second line of defence rather
        than the only one."""
        profile = TableProfile(
            name="t",
            row_count=0,
            column_count=1,
            size_bytes=0,
            columns={"c": ColumnProfile("c", "Int64", 0, 0, 0.0, distinct_count=0)},
        )

        generate_insights(profile)

        assert profile.warnings == ["Table is empty"]
        assert profile.columns["c"].warnings == []

    def test_a_table_with_rows_does_analyse_its_columns(self):
        """Non-vacuity for the short circuit."""
        profile = TableProfile(
            name="t",
            row_count=10,
            column_count=1,
            size_bytes=1,
            columns={"c": ColumnProfile("c", "Int64", 10, 10, 100.0, distinct_count=1)},
        )

        generate_insights(profile)

        assert profile.warnings == []
        assert profile.columns["c"].warnings
