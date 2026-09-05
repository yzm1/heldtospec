"""The reference `future_date_check` compares against, and how it is resolved.

`reference_date` is what a config supplies to say "future relative to when",
and it arrives in four shapes: absent, a string from YAML, a naive datetime, or
an aware one. The column it is compared against is itself either a `Date`, a
naive `Datetime`, or a `Datetime` with a time zone. `_coerce_reference` has to
land on a value polars will accept for every combination, and its docstring
records two failures it was written to fix -- a string reference reaching
polars unparsed, and a naive default that a tz-aware column could not be
compared to. Both surfaced as an error, which fails a run.

The fix is in; the *resolution* was not pinned. Mutation could truncate a
timed reference to midnight against a `Datetime` column, or skip the
awareness-matching entirely, and nothing failed. Those are not crashes -- the
first silently moves the line by up to a day, and the second only crashes for
combinations no test built.

**The reference the metric actually used is published** in
`details['reference_date']`, so each case here asserts the resolved moment as
well as the count. A count alone cannot tell "12:00+02:00 was converted to
10:00 UTC" from "the offset was discarded and 12:00 kept" unless the fixture
is chosen to separate them -- so it is: a row sits at 11:00, between the two
readings, and the two answers differ by it.
"""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from heldtospec.metrics.validity.temporal import FutureDateCheck

UTC = dt.timezone.utc
METRIC = FutureDateCheck()

#: 11:00 sits between the two readings a mishandled offset would give.
NAIVE_ROWS = [
    dt.datetime(2026, 3, 2, 10, 0),
    dt.datetime(2026, 3, 2, 11, 0),
    dt.datetime(2026, 3, 2, 14, 0),
]
AWARE_ROWS = [moment.replace(tzinfo=UTC) for moment in NAIVE_ROWS]


def _check(rows: list, **kwargs):
    return METRIC(pl.LazyFrame({"t": pl.Series("t", rows)}), **kwargs)


class TestAStringReferenceFromAConfig:
    """What YAML naturally produces, and the shape the signature accepts."""

    def test_the_time_of_day_survives(self):
        """Against a `Datetime` column the reference is a moment, not a day.
        Truncating it to midnight moves the line by up to twenty-four hours,
        and every row in that window changes side."""
        result = _check(NAIVE_ROWS, reference_date="2026-03-02T12:00:00")

        assert result.details["reference_date"] == "2026-03-02 12:00:00"
        assert result.value == 1

    def test_a_date_only_string_means_midnight(self):
        result = _check(NAIVE_ROWS, reference_date="2026-03-02")

        assert result.details["reference_date"] == "2026-03-02 00:00:00"
        assert result.value == 3

    def test_against_a_date_column_the_time_is_dropped(self):
        """A `Date` column has no time of day, so the reference must not
        either -- polars will not compare the two otherwise."""
        rows = [dt.date(2026, 3, 1), dt.date(2026, 3, 3)]

        result = _check(rows, reference_date="2026-03-02T12:00:00")

        assert result.error is None
        assert result.details["reference_date"] == "2026-03-02"
        assert result.value == 1

    def test_a_string_that_is_not_a_date_says_so(self):
        result = _check(NAIVE_ROWS, reference_date="not-a-date")

        assert result.value is None
        assert "Could not parse reference_date" in result.error
        assert "not-a-date" in result.error


class TestMatchingTheColumnsAwareness:
    """polars refuses to compare an aware column to a naive literal, or the
    reverse, so the reference is adjusted to match the column."""

    def test_an_offset_reference_against_a_naive_column_is_converted(self):
        """Not discarded: `12:00+02:00` is `10:00` UTC, and the row at 11:00
        is what separates the two readings. Dropping the offset instead would
        leave the line at 12:00 and report one row instead of two."""
        result = _check(NAIVE_ROWS, reference_date="2026-03-02T12:00:00+02:00")

        assert result.error is None
        assert result.details["reference_date"] == "2026-03-02 10:00:00"
        assert result.value == 2

    def test_and_the_same_moment_written_as_utc_agrees(self):
        """Non-vacuity: the row above must be the conversion, not the string."""
        result = _check(NAIVE_ROWS, reference_date="2026-03-02T10:00:00")

        assert result.value == 2

    def test_a_naive_reference_against_an_aware_column_is_read_as_utc(self):
        result = _check(AWARE_ROWS, reference_date="2026-03-02T12:00:00")

        assert result.error is None
        assert "+00:00" in result.details["reference_date"]
        assert result.value == 1

    def test_an_aware_reference_against_an_aware_column_is_left_alone(self):
        """The case with nothing to adjust. Converting it to naive anyway
        makes polars refuse the comparison, which is the failure this
        function exists to prevent."""
        result = _check(AWARE_ROWS, reference_date="2026-03-02T12:00:00Z")

        assert result.error is None
        assert result.value == 1

    def test_an_offset_reference_against_an_aware_column_keeps_its_offset(self):
        result = _check(AWARE_ROWS, reference_date="2026-03-02T12:00:00+02:00")

        assert result.error is None
        assert result.value == 2, (
            "12:00+02:00 is 10:00 UTC, which is the first row exactly -- and "
            "the comparison is strict, so only the two after it count"
        )

    @pytest.mark.parametrize(
        ("rows", "reference"),
        [
            (AWARE_ROWS, dt.datetime(2026, 3, 2, 12, 0)),
            (NAIVE_ROWS, dt.datetime(2026, 3, 2, 12, 0, tzinfo=UTC)),
        ],
        ids=["aware column, naive datetime", "naive column, aware datetime"],
    )
    def test_a_datetime_object_is_matched_the_same_way(self, rows, reference):
        """The signature accepts a `datetime` as well as a string, and it
        reaches the same adjustment by a different route."""
        result = _check(rows, reference_date=reference)

        assert result.error is None
        assert result.value == 1


class TestTheDefaultReference:
    def test_it_is_now_and_nothing_is_in_the_future(self):
        past = [dt.datetime(2020, 1, 1), dt.datetime(2021, 1, 1)]

        assert _check(past).value == 0

    def test_a_genuinely_future_row_is_counted(self):
        rows = [dt.datetime(2020, 1, 1), dt.datetime(2500, 1, 1)]

        assert _check(rows).value == 1

    def test_it_matches_an_aware_column_too(self):
        """The second failure the docstring records: a naive `datetime.now()`
        could not be compared to a tz-aware column at all."""
        rows = [
            dt.datetime(2020, 1, 1, tzinfo=UTC),
            dt.datetime(2500, 1, 1, tzinfo=UTC),
        ]

        result = _check(rows)

        assert result.error is None
        assert result.value == 1

    def test_and_a_date_column(self):
        result = _check([dt.date(2020, 1, 1), dt.date(2500, 1, 1)])

        assert result.error is None
        assert result.value == 1


class TestColumnsItWillNotJudge:
    """Only `Date` and `Datetime` carry a point in time to compare.

    The guard states that twice -- an `isinstance` against `TEMPORAL_DTYPES`
    and a membership test against the same two dtypes spelled out. The two
    halves cannot disagree, so the mutant joining them with `or` is equivalent
    and is left alive; what the guard *decides* is asserted here instead.
    """

    @pytest.mark.parametrize(
        ("label", "rows"),
        [
            ("time", [dt.time(1, 0)]),
            ("duration", [dt.timedelta(hours=1)]),
            ("integer", [1, 2]),
            ("text", ["2026-03-02"]),
        ],
    )
    def test_a_column_with_no_point_in_time_is_declined(self, label: str, rows: list):
        result = _check(rows)

        assert result.value is None
        assert "not a date or datetime" in result.details["reason"]

    @pytest.mark.parametrize(
        ("label", "rows"),
        [("date", [dt.date(2500, 1, 1)]), ("datetime", [dt.datetime(2500, 1, 1)])],
    )
    def test_the_two_it_accepts(self, label: str, rows: list):
        """Non-vacuity: the guard must not be declining everything."""
        result = _check(rows)

        assert result.value == 1

    def test_a_frame_with_no_columns_says_so(self):
        result = METRIC(pl.LazyFrame({}))

        assert result.value is None
        assert "No columns" in result.error
