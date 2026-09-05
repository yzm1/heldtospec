"""What `cross_run_output_stability` can measure the spread of, and what it says
when it cannot.

The metric admits any column polars calls numeric or temporal, and then hands
the max and the min to `_distance`, which knows how to subtract four kinds of
value. Two column types satisfied the guard and not the arithmetic:

* a `Time` column -- temporal by every definition, and the natural column for
  "did the nightly batch finish at the same hour it always does";
* a `Decimal` column -- numeric by polars, and the type a money column has.

Both fell to the unsupported-types branch, where `_safe_distance` logged a
warning and returned `None`. The metric then returned `value=None` with
`error=None`, which downstream is not "could not measure" but "measured,
nothing to report" -- against a docstring that promises every unmeasurable
case carries an error saying which.

So three things changed and are pinned here. `Time` is measured in seconds,
like the three temporal kinds beside it. `Decimal` is measured with the other
numbers. And a value the arithmetic genuinely cannot take now produces an
error rather than a silent `None`.

`_distance` and `_safe_distance` are exercised directly as well as through the
metric. Their type dispatch is a chain of conjunctions -- `isinstance(end, X)
and isinstance(start, X)` -- and a single polars series always yields a matched
pair, so no column can reach a mismatched one. The mismatch is what those
conjunctions exist to reject, and testing it through the metric is impossible
by construction.
"""

from __future__ import annotations

import datetime
import decimal
import logging

import polars as pl
import pytest

from heldtospec.metrics.stability_checks import (
    CrossRunOutputStability,
    _distance,
    _safe_distance,
)

METRIC = CrossRunOutputStability()

HOUR = 3600.0
DAY = 86400.0


def _spread(values, dtype=None):
    series = pl.Series("v", values, dtype=dtype) if dtype else pl.Series("v", values)
    return METRIC(pl.LazyFrame({"v": series}))


class TestTheKindsOfColumnItMeasures:
    """Every kind reports a number, and temporal kinds report seconds."""

    def test_a_float_column_reports_the_range(self):
        result = _spread([1.0, 5.5, 3.0])

        assert result.value == 4.5
        assert result.details["range"] == 4.5

    def test_an_integer_column_does_too(self):
        assert _spread([1, 5, 3]).value == 4.0

    def test_a_decimal_column_is_numeric_and_must_answer(self):
        """polars reports `Decimal` as numeric, and a money column is the most
        natural thing to check for stability. It used to return nothing."""
        values = [decimal.Decimal("1.50"), decimal.Decimal("4.25")]

        result = _spread(values, dtype=pl.Decimal(10, 2))

        assert result.error is None
        assert result.value == pytest.approx(2.75)

    def test_a_datetime_column_reports_seconds(self):
        result = _spread([datetime.datetime(2026, 1, 1), datetime.datetime(2026, 1, 3)])

        assert result.value == 2 * DAY

    def test_a_date_column_reports_seconds(self):
        result = _spread([datetime.date(2026, 1, 1), datetime.date(2026, 1, 4)])

        assert result.value == 3 * DAY

    def test_a_duration_column_reports_seconds(self):
        result = _spread([datetime.timedelta(hours=1), datetime.timedelta(hours=5)])

        assert result.value == 4 * HOUR

    def test_a_time_column_reports_seconds_within_the_day(self):
        """The clock times of a nightly batch: 01:00 to 05:30 is four and a
        half hours of spread, whatever day each reading came from."""
        result = _spread([datetime.time(1, 0), datetime.time(5, 30)])

        assert result.error is None
        assert result.value == pytest.approx(4.5 * HOUR)

    def test_the_drift_of_a_time_column_is_measured_too(self):
        """`drift` is first-to-last and absolute, so it is a second, separate
        call into the same arithmetic."""
        result = _spread([datetime.time(9, 0), datetime.time(7, 0)])

        assert result.details["drift"] == pytest.approx(2 * HOUR)

    def test_a_single_reading_has_no_spread(self):
        result = _spread([datetime.time(9, 0)])

        assert result.value == 0.0
        assert result.details["drift"] == 0.0


class TestWhenItCannotMeasureAnything:
    """Every such case carries an error, which is what the docstring says."""

    def test_a_text_column_is_refused_before_the_arithmetic(self):
        result = _spread(["a", "b"])

        assert result.value is None
        assert "not numeric/temporal" in result.error

    def test_an_empty_column_says_so(self):
        result = METRIC(pl.LazyFrame({"v": []}, schema={"v": pl.Float64}))

        assert result.value is None
        assert "No non-null values" in result.error

    def test_a_frame_with_no_columns_says_so(self):
        result = METRIC(pl.LazyFrame({}))

        assert result.value is None
        assert "No columns" in result.error

    def test_no_path_returns_a_value_of_none_without_an_error(self):
        """The property the docstring states, over every shape above.

        A `MetricResult` with no value and no error reads downstream as
        "measured, nothing to report" rather than "could not measure", and a
        threshold on it is quietly never evaluated.
        """
        shapes = [
            (["a", "b"], None),
            ([1.0, 2.0], None),
            ([datetime.time(1, 0), datetime.time(2, 0)], None),
            ([decimal.Decimal("1.0"), decimal.Decimal("2.0")], pl.Decimal(10, 2)),
        ]

        for values, dtype in shapes:
            result = _spread(values, dtype=dtype)
            assert (result.value is None) == (result.error is not None), (
                f"{values!r} returned value={result.value!r} error={result.error!r}"
            )


class TestTheSubtractionItself:
    """`_distance` and `_safe_distance`, at the mismatches a column cannot
    produce.

    Each branch is `isinstance(end, K) and isinstance(start, K)`. One polars
    series always yields two values of one kind, so a mismatched pair cannot
    arrive through the metric -- which is exactly why the conjunctions were
    never exercised, and why they are exercised here directly.
    """

    MISMATCHES = [
        (5.0, datetime.datetime(2026, 1, 1)),
        (datetime.datetime(2026, 1, 1), 5.0),
        (datetime.timedelta(hours=1), datetime.time(1, 0)),
        (datetime.time(1, 0), datetime.date(2026, 1, 1)),
        (datetime.date(2026, 1, 1), datetime.timedelta(hours=1)),
    ]

    @pytest.mark.parametrize(
        ("end", "start"), MISMATCHES, ids=lambda v: type(v).__name__
    )
    def test_two_kinds_that_do_not_subtract_are_refused(self, end, start):
        """Each conjunction has to hold for *both* operands. Loosening any of
        them lets a mismatched pair into a branch that cannot take it.

        The whole message is asserted, not the two type names within it. A
        loosened branch also raises `TypeError`, and Python's own text for
        `float(a_datetime)` names both types as well -- so a test that looked
        for the names alone passed for the mutant it was written to catch.
        Only this exact sentence means the pair reached the branch that
        *recognises* it as unsupported rather than one that merely choked.
        """
        expected = (
            f"unsupported value types {type(end).__name__}/{type(start).__name__}"
        )

        with pytest.raises(TypeError) as raised:
            _distance(end, start, absolute=False)

        assert str(raised.value) == expected

    def test_a_matching_pair_of_each_kind_is_accepted(self):
        """Non-vacuity: the refusals above must be about the mismatch."""
        assert _distance(5.0, 2.0, absolute=False) == 3.0
        assert (
            _distance(
                datetime.timedelta(hours=3), datetime.timedelta(hours=1), absolute=False
            )
            == 2 * HOUR
        )
        assert (
            _distance(datetime.time(3, 0), datetime.time(1, 0), absolute=False)
            == 2 * HOUR
        )
        assert (
            _distance(
                datetime.date(2026, 1, 2), datetime.date(2026, 1, 1), absolute=False
            )
            == DAY
        )

    def test_two_numbers_of_different_kinds_still_subtract(self):
        """`Decimal` and `float` are both numbers but `float - Decimal` is not
        an operation, so both sides are widened before subtracting."""
        assert _distance(decimal.Decimal("4.25"), 1.5, absolute=False) == pytest.approx(
            2.75
        )

    def test_the_sign_is_kept_unless_the_caller_asks_otherwise(self):
        """`range` wants the signed difference of max and min; `drift` wants
        the absolute distance from first to last."""
        assert _distance(1.0, 5.0, absolute=False) == -4.0
        assert _distance(1.0, 5.0, absolute=True) == 4.0

    def test_a_missing_endpoint_is_not_a_distance_and_not_a_complaint(self, caplog):
        """`_safe_distance` returns None for a missing endpoint without
        logging: there is nothing wrong with the data, there is simply nothing
        to measure. Narrowing the guard sends `None` into the arithmetic, and
        the operator gets a warning about unsupported types instead.
        """
        with caplog.at_level(logging.WARNING, logger="heldtospec"):
            assert (
                _safe_distance(None, 5.0, absolute=False, label="range", column="c")
                is None
            )
            assert (
                _safe_distance(5.0, None, absolute=False, label="range", column="c")
                is None
            )
            assert (
                _safe_distance(None, None, absolute=False, label="range", column="c")
                is None
            )

        assert caplog.text == ""

    def test_a_pair_it_cannot_subtract_is_reported_against_its_column(self, caplog):
        with caplog.at_level(logging.WARNING, logger="heldtospec"):
            result = _safe_distance(
                5.0,
                datetime.datetime(2026, 1, 1),
                absolute=False,
                label="drift",
                column="finished_at",
            )

        assert result is None
        assert "drift" in caplog.text
        assert "finished_at" in caplog.text
