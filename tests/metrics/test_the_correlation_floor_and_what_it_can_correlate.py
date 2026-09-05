"""`pearson_r`'s three boundaries: two rows, one numeric column, and the floor.

The metric answers with the strongest absolute correlation it found, and
`min_abs_correlation` turns that into a gate. Three comparisons decide what it
does, and mutation left all three free.

**Two rows.** A correlation needs at least two points, and exactly two is
enough -- it is the definition's own minimum, and the answer is always ±1
because two points determine a line. Narrowing the guard refuses a legitimate
computation; widening it divides by zero. Only the exact value distinguishes
them.

**One numeric column of the pair.** Both the predictor and the target must be
numeric, and the check is a conjunction. The existing tests pass two text
columns, which is the single case where an `and` and an `or` agree. A text
predictor against a numeric target is the case that separates them, and it is
also the commoner one: a frame usually has some numeric columns and some not.

**The floor.** `min_abs_correlation: 0.9` on data whose strongest predictor
reaches exactly 0.9 must pass -- the parameter names the weakest correlation
that is still acceptable, so a value at it is acceptable. The floor is
configured to be exactly the number the metric published, which is the
construction used for every other configured bound in `metrics/`.
"""

from __future__ import annotations

import datetime

import polars as pl
import pytest

from heldtospec.metrics.correlation import pearson_r

#: A predictor that correlates strongly but not perfectly, plus one that is
#: shuffled, so `strongest` has to actually choose between them.
PREDICTORS = {"a": [1.0, 2.0, 3.0, 4.0], "b": [4.0, 1.0, 3.0, 2.0]}
TARGET = [2.0, 4.0, 5.0, 9.0]


def _run(predictors: dict, target: list, **kwargs):
    return pearson_r(pl.LazyFrame(predictors), pl.Series("target", target), **kwargs)


class TestHowManyRowsItTakes:
    def test_two_rows_are_enough(self):
        """Two points determine a line, so the correlation is exactly one."""
        result = _run({"a": [1.0, 2.0]}, [2.0, 4.0])

        assert result.error is None
        assert result.value == 1.0

    def test_two_rows_sloping_the_other_way_are_too(self):
        """The value is absolute, so the sign lives in `strongest_r`."""
        result = _run({"a": [1.0, 2.0]}, [4.0, 2.0])

        assert result.value == 1.0
        assert result.details["strongest_r"] == -1.0

    def test_one_row_is_not(self):
        result = _run({"a": [1.0]}, [2.0])

        assert result.value is None
        assert "At least 2 rows" in result.error

    def test_and_still_carries_the_key_a_consumer_indexes(self):
        """`details['correlations']` is documented as always present, so a
        consumer can read it without a guard."""
        assert _run({"a": [1.0]}, [2.0]).details["correlations"] == {}


class TestWhichColumnsItCanCorrelate:
    def test_a_text_predictor_against_a_numeric_target_is_undefined(self):
        """Not zero, and not an error for the whole frame: this one predictor
        has no coefficient, and the numeric one beside it still does."""
        result = _run({"a": ["p", "q", "r"], "b": [1.0, 2.0, 3.0]}, [1.0, 2.0, 4.0])

        assert result.details["correlations"]["a"] is None
        assert result.details["correlations"]["b"] is not None
        assert result.details["strongest_predictor"] == "b"

    def test_a_numeric_predictor_against_a_text_target_is_too(self):
        """The other half of the conjunction. A whole frame of predictors goes
        uncorrelated when the target is the text column, which is a different
        mistake from one bad predictor."""
        result = _run({"a": [1.0, 2.0, 3.0]}, ["p", "q", "r"])

        assert result.details["correlations"]["a"] is None
        assert result.value is None

    def test_two_numeric_columns_are_correlated(self):
        """Non-vacuity for both rows above."""
        result = _run({"a": [1.0, 2.0, 3.0]}, [1.0, 2.0, 4.0])

        assert result.details["correlations"]["a"] is not None


class TestTheDtypesItDeclinesEvenThoughPolarsWouldAnswer:
    """`is_numeric()` is narrower than what `pl.corr` will compute.

    Polars returns a coefficient for Boolean, Date, Datetime and Duration
    columns -- it correlates their physical representation. `pearson_r` asks
    `dtype.is_numeric()` first, which is False for all four, so it records
    `None` for them instead.

    That is a decision, not an accident, and it is the reason the guard is not
    redundant with the `try`/`except` below it: without the guard these four
    would each come back with a number. Whether they *should* is a question
    for the maintainers -- a Boolean predictor against a numeric target is a
    point-biserial correlation, which is a real statistic, and a Date
    predictor is a trend over time. Both are things a data scientist would
    expect to work.

    Pinned as it stands, with the polars behaviour asserted alongside, so that
    changing the answer is a deliberate act rather than a silent consequence
    of touching the guard.
    """

    TARGET = [1.0, 2.0, 3.0, 4.0]

    CASES = {
        "bool": [True, False, True, False],
        "date": [datetime.date(2026, 1, day) for day in (1, 2, 3, 4)],
        "datetime": [datetime.datetime(2026, 1, day) for day in (1, 2, 3, 4)],
        "duration": [datetime.timedelta(hours=hour) for hour in range(4)],
    }

    @pytest.mark.parametrize("kind", sorted(CASES))
    def test_polars_would_return_a_number_for_it(self, kind: str):
        """Non-vacuity: if polars refused these too, the rows below would be
        testing nothing and the guard would be dead weight."""
        frame = pl.DataFrame({"_x": self.CASES[kind], "_y": self.TARGET})

        assert frame.select(pl.corr("_x", "_y")).item() is not None

    @pytest.mark.parametrize("kind", sorted(CASES))
    def test_but_the_metric_records_no_coefficient(self, kind: str):
        result = _run({"a": self.CASES[kind]}, self.TARGET)

        assert result.details["correlations"]["a"] is None

    def test_and_a_frame_of_only_those_produces_no_value(self):
        result = _run({"a": self.CASES["bool"]}, self.TARGET)

        assert result.value is None
        assert "numeric" in result.error, (
            "the message has to name the reason, since the columns look "
            "perfectly correlatable to whoever supplied them"
        )


class TestTheFloorOnTheStrongestCorrelation:
    """`min_abs_correlation`, at exactly the value it names."""

    def _strongest(self) -> float:
        """What the metric published, with no floor configured."""
        return _run(PREDICTORS, TARGET).value

    def test_the_fixture_correlates_strongly_but_not_perfectly(self):
        """Guard: a floor at 1.0 would make the rows below trivial."""
        strongest = self._strongest()

        assert 0.5 < strongest < 1.0

    def test_a_floor_exactly_at_the_strongest_is_met(self):
        result = _run(PREDICTORS, TARGET, min_abs_correlation=self._strongest())

        assert result.error is None, (
            "the floor names the weakest correlation that is still acceptable"
        )

    def test_a_floor_a_hair_above_it_is_not(self):
        strongest = self._strongest()

        result = _run(PREDICTORS, TARGET, min_abs_correlation=strongest * 1.0001)

        assert result.error is not None
        assert "No predictor reached" in result.error

    def test_the_failure_names_the_predictor_that_came_closest(self):
        """So the reader knows whether they were nearly there or nowhere."""
        result = _run(PREDICTORS, TARGET, min_abs_correlation=0.999)

        assert result.details["strongest_predictor"] in result.error
        assert str(result.details["strongest_r"]) in result.error

    def test_a_floor_that_is_met_leaves_no_trace_in_the_details(self):
        """`min_abs_correlation` is recorded in `details` only when it fires,
        the same way the key check records only the problems it found."""
        met = _run(PREDICTORS, TARGET, min_abs_correlation=0.5)

        assert "min_abs_correlation" not in met.details

    def test_and_is_recorded_when_it_does_fire(self):
        missed = _run(PREDICTORS, TARGET, min_abs_correlation=0.999)

        assert missed.details["min_abs_correlation"] == 0.999

    def test_the_value_is_reported_either_way(self):
        """A breach is an error, not a refusal to answer: the number is still
        there for whoever wants to see how far off it was."""
        missed = _run(PREDICTORS, TARGET, min_abs_correlation=0.999)

        assert missed.value == pytest.approx(self._strongest())
