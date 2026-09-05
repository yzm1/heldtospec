"""The number PSI reports, and the two columns KS refuses to compare.

`population_stability_index` is the metric an ML team sets a gate on: below
0.1 is stable, above 0.25 is a significant shift. The existing tests check the
*direction* -- identical data scores zero, shifted data scores "above the
significant band" -- which is the right first question and leaves the
magnitude entirely free. Mutation confirmed it: the bin edges could be
computed from `buckets - 1` instead of `buckets + 1`, and the log could take a
product where the formula takes a ratio, and every assertion still held.

A direction is not a gate. `> 0.25` passes for 0.3 and for 30, and the number
between those is what decides whether a model gets retrained.

**The oracle is arithmetic, not a second run.** With two buckets the bin edge
is the median of the expected column, so the counts on each side are chosen
rather than measured, and PSI reduces to a two-term sum that this file
evaluates from the published definition:

    PSI = sum over bins of (actual% - expected%) * ln(actual% / expected%)

The fixture puts 75% of the actual column below the expected median against a
50/50 expected split, so both terms are non-zero and neither is clipped by the
epsilon floor -- the result is a closed-form number, not a transcription of
what the code returned.

`ks_test`'s survivors are its two guards. Both are conjunctions over the two
columns it compares, and both were only ever tried with *both* halves wrong,
which is the one case where an `and` and an `or` agree.
"""

from __future__ import annotations

import math

import polars as pl
import pytest

from heldtospec.metrics.stats import KSTest, PopulationStabilityIndex

#: 0 to 99, so the median split falls at 49.5 and each half holds fifty.
EXPECTED = [float(i) for i in range(100)]

#: Seventy-five values below that split and twenty-five above it.
ACTUAL_SHIFTED = [float(i % 50) for i in range(75)] + [
    float(50 + (i % 50)) for i in range(25)
]


def _psi(actual, expected, **kwargs):
    frame = pl.LazyFrame({"a": actual, "b": expected})
    return PopulationStabilityIndex()(frame, actual="a", expected="b", **kwargs)


class TestThePSINumber:
    """The value, not just which side of a band it falls on."""

    def test_the_fixture_splits_the_way_the_arithmetic_below_assumes(self):
        """Guard: the closed form is only the right answer for this split."""
        below = sum(1 for value in ACTUAL_SHIFTED if value < 49.5)

        assert (below, len(ACTUAL_SHIFTED)) == (75, 100)
        assert sum(1 for value in EXPECTED if value < 49.5) == 50

    def test_it_matches_the_formula_evaluated_by_hand(self):
        """Two bins, so PSI is two terms and both are computable here."""
        expected_psi = (0.75 - 0.50) * math.log(0.75 / 0.50) + (0.25 - 0.50) * math.log(
            0.25 / 0.50
        )

        result = _psi(ACTUAL_SHIFTED, EXPECTED, buckets=2)

        assert result.value == pytest.approx(expected_psi, rel=1e-12)

    def test_the_number_is_the_one_the_documented_bands_are_about(self):
        """Sanity on the scale itself: this shift is "significant" by the
        docstring's own thresholds, and not by three orders of magnitude."""
        value = _psi(ACTUAL_SHIFTED, EXPECTED, buckets=2).value

        assert 0.25 < value < 0.5

    def test_no_drift_is_exactly_zero(self):
        """Every term vanishes when the two distributions agree; a formula
        that multiplied where it divides would not vanish."""
        assert _psi(EXPECTED, EXPECTED, buckets=2).value == 0.0

    def test_the_measure_is_symmetric_in_its_two_columns(self):
        """PSI's `(a - e) * ln(a / e)` is symmetric under swapping a and e --
        a property of the formula, not of any particular data, and one that a
        sign or an operator error breaks.
        """
        forward = _psi(ACTUAL_SHIFTED, EXPECTED, buckets=2).value
        backward = _psi(EXPECTED, ACTUAL_SHIFTED, buckets=2).value

        assert forward == pytest.approx(backward, rel=1e-9)

    def test_it_is_never_negative(self):
        """PSI is a divergence: every term is `(a - e) * ln(a / e)`, and the
        two factors always share a sign, so no term can be negative.

        The closed form above is evaluated against a 50/50 expected split,
        where the expected share is the same in both bins -- and on a uniform
        expected distribution a ratio and a product inside the logarithm give
        the *same* answer, because the difference between them is
        `2 * sum((a - e) * ln e)` and `sum(a) = sum(e) = 1`. So it takes an
        uneven expected split to tell them apart, and the property that
        separates them is this one: with unequal bins the product form goes
        negative, which no divergence can.

        The expected column below carries ties, so two of its quantile edges
        coincide and collapse, leaving bins of unequal width.
        """
        tied_expected = [0.0] * 40 + [float(i) for i in range(1, 61)]
        drifted = [0.0] * 10 + [float(i) for i in range(1, 91)]

        for buckets in (2, 3, 4, 5, 10):
            value = _psi(drifted, tied_expected, buckets=buckets).value
            assert value >= 0.0, f"PSI went negative at buckets={buckets}: {value}"

    def test_it_grows_as_the_two_distributions_move_apart(self):
        """The other half of being a divergence, and the reason a band like
        0.25 means anything at all."""
        base = [float(i) for i in range(100)]
        readings = [
            _psi([x + shift for x in base], base, buckets=5).value
            for shift in (0, 10, 25, 50, 100)
        ]

        assert readings == sorted(readings), readings
        assert readings[0] == 0.0

    def test_asking_for_more_buckets_still_returns_a_number(self):
        """Non-vacuity for the bin-edge arithmetic: the count of edges is
        `buckets + 1`, and getting it wrong leaves `np.histogram` with a bin
        array it cannot use at all.
        """
        result = _psi(ACTUAL_SHIFTED, EXPECTED, buckets=5)

        assert result.error is None
        assert result.value > 0.25


class TestWhichBranchPSITakes:
    """Numeric binning or categorical comparison, and where it switches.

    A numeric column with fewer distinct values than buckets cannot be split
    into quantiles, so PSI compares its values as categories instead and says
    so in `details['is_numeric']`. The switch is a comparison against the
    bucket count, and which side of it "equal" falls on was undefended.
    """

    def _branch(self, distinct: int, buckets: int) -> bool:
        column = [float(i % distinct) for i in range(100)]
        return _psi(column, column, buckets=buckets).details["is_numeric"]

    def test_exactly_as_many_distinct_values_as_buckets_is_still_numeric(self):
        assert self._branch(distinct=10, buckets=10) is True

    def test_one_fewer_falls_back_to_categorical(self):
        assert self._branch(distinct=9, buckets=10) is False

    def test_plenty_of_distinct_values_is_numeric(self):
        assert self._branch(distinct=50, buckets=10) is True

    def test_the_branch_is_reported_either_way(self):
        """It is the only signal a user has about how their data was
        compared, so it must always be present."""
        for distinct in (2, 9, 10, 50):
            details = _psi(
                [float(i % distinct) for i in range(100)],
                [float(i % distinct) for i in range(100)],
                buckets=10,
            ).details
            assert "is_numeric" in details, distinct


class TestWhatKSRefusesToCompare:
    """Two guards, each a conjunction over the pair of columns."""

    FRAME = pl.LazyFrame(
        {
            "a": [1.0, 2.0, 3.0, 4.0],
            "b": [4.0, 5.0, 6.0, 7.0],
            "label": ["w", "x", "y", "z"],
        }
    )

    def _ks(self, actual: str, expected: str):
        return KSTest()(self.FRAME, actual=actual, expected=expected)

    def test_two_numeric_columns_are_compared(self):
        """Guard: the refusals below mean nothing if nothing is accepted."""
        result = self._ks("a", "b")

        assert result.error is None
        assert 0.0 <= result.value <= 1.0
        assert "p_value" in result.details

    @pytest.mark.parametrize(
        ("actual", "expected"),
        [("a", "absent"), ("absent", "b"), ("absent", "missing")],
        ids=["expected missing", "actual missing", "both missing"],
    )
    def test_a_column_that_is_not_there_is_named_by_us(self, actual, expected):
        """Only the both-missing row was covered, and it is the one row where
        an `and` behaves like the `or`. With one column present, the metric
        would fall past its own guard into polars and relay a resolver
        traceback in the `error` field instead of saying what was wrong."""
        result = self._ks(actual, expected)

        assert result.value is None
        assert result.error == "Columns not found"

    @pytest.mark.parametrize(
        ("actual", "expected"),
        [("a", "label"), ("label", "b")],
        ids=["expected is text", "actual is text"],
    )
    def test_one_text_column_is_refused(self, actual, expected):
        """A Kolmogorov-Smirnov statistic between numbers and strings is not
        a weaker comparison, it is not a comparison."""
        result = self._ks(actual, expected)

        assert result.value is None
        assert result.error == "Requires numeric data"
