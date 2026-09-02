from datetime import datetime, time, timedelta, timezone

import polars as pl
import pytest

from heldtospec.metrics.temporal import (
    DuplicateTimestamps,
    TimestampOrdering,
    business_hours_check,
    data_age_hours,
    gap_detection,
    late_arriving_data,
    sequence_gaps,
)


def test_late_arriving_data():
    cutoff = "2023-01-01T12:00:00"
    df = pl.LazyFrame(
        {
            "ts": [
                datetime(2023, 1, 1, 10, 0),  # OK
                datetime(
                    2023, 1, 1, 12, 0
                ),  # OK (inclusive? logic was > cutoff, so <= is OK)
                datetime(2023, 1, 1, 12, 0, 1),  # Late
                datetime(2023, 1, 2, 10, 0),  # Late
            ]
        }
    )

    # 2 OK, 2 Late. 50%.
    result = late_arriving_data(df, cutoff_timestamp=cutoff)
    assert result.value == 50.0
    assert result.details["late_count"] == 2


def test_business_hours_check_datetime():
    df = pl.LazyFrame(
        {
            "ts": [
                datetime(2023, 1, 2, 10, 0),  # Mon, 10am (OK)
                datetime(2023, 1, 2, 18, 0),  # Mon, 6pm (Fail)
                datetime(2023, 1, 7, 10, 0),  # Sat, 10am (Fail weekend)
                datetime(2023, 1, 3, 9, 0),  # Tue, 9am (OK inclusive)
                datetime(2023, 1, 3, 16, 59),  # Tue, 4:59pm (OK)
            ]
        }
    )

    # 9-17, Mon-Fri
    # OK: Mon 10am, Tue 9am, Tue 4:59pm -> 3
    # Fail: Mon 6pm, Sat 10am -> 2
    # Total 5. Score 60.0

    result = business_hours_check(df, start_hour=9, end_hour=17, weekdays_only=True)
    assert result.value == 60.0


def test_business_hours_check_time_only():
    df = pl.LazyFrame(
        {
            "t": [
                time(10, 0),  # OK
                time(18, 0),  # Fail
                time(8, 59),  # Fail
            ]
        }
    )

    # Weekdays ignored for Time column
    result = business_hours_check(df, start_hour=9, end_hour=17, weekdays_only=True)
    assert result.value == pytest.approx(33.333333)


def test_business_hours_check_custom_hours():
    df = pl.LazyFrame(
        {
            "ts": [
                datetime(2023, 1, 2, 8, 0),  # Mon 8am (OK)
                datetime(2023, 1, 2, 20, 0),  # Mon 8pm (OK)
                datetime(2023, 1, 2, 22, 0),  # Mon 10pm (Fail)
            ]
        }
    )

    # 8-21
    result = business_hours_check(df, start_hour=8, end_hour=21)
    assert result.value == pytest.approx(66.666666)


def test_business_hours_check_weekends_allowed():
    df = pl.LazyFrame(
        {
            "ts": [
                datetime(2023, 1, 7, 10, 0),  # Sat 10am
            ]
        }
    )

    result = business_hours_check(df, weekdays_only=False)
    assert result.value == 100.0


def test_business_hours_check_invalid_type():
    df = pl.LazyFrame({"s": ["a", "b"]})
    result = business_hours_check(df)
    assert result.value is None


def test_duplicate_timestamps():
    df = pl.LazyFrame(
        {
            "ts": [
                datetime(2023, 1, 1, 10, 0),
                datetime(2023, 1, 1, 10, 0),  # Duplicate
                datetime(2023, 1, 1, 11, 0),
                datetime(2023, 1, 1, 12, 0),
                datetime(2023, 1, 1, 12, 0),  # Duplicate
                datetime(2023, 1, 1, 12, 0),  # Duplicate (2nd)
            ]
        }
    )
    # Total 6 rows. Unique values: 10:00, 11:00, 12:00 (3 unique).
    # Duplicates = 6 - 3 = 3.
    metric = DuplicateTimestamps()
    result = metric(df)
    assert result.value == 3


def test_gap_detection():
    df = pl.LazyFrame(
        {
            "ts": [
                datetime(2023, 1, 1, 10, 0),
                datetime(
                    2023, 1, 1, 11, 0
                ),  # 1h gap (OK if freq=1h, diff is 1h, not > 1h)
                datetime(2023, 1, 1, 13, 0),  # 2h gap (Gap > 1h)
                datetime(2023, 1, 1, 14, 0),  # 1h gap
            ]
        }
    )

    # Freq 1h. Gaps > 1h.
    # 10->11: 1h (Not > 1h)
    # 11->13: 2h (Gap)
    # 13->14: 1h (Not > 1h)
    # Total 1 gap.

    result = gap_detection(df, frequency="1h")
    assert result.value == 1

    # Freq 30m.
    # 10->11: 1h (> 30m) -> Gap
    # 11->13: 2h (> 30m) -> Gap
    # 13->14: 1h (> 30m) -> Gap
    # Total 3 gaps.
    result = gap_detection(df, frequency="30m")
    assert result.value == 3


def test_sequence_gaps():
    df = pl.LazyFrame({"id": [1, 2, 4, 5]})
    # 1->2: diff 1 (OK)
    # 2->4: diff 2 (Gap > 1)
    # 4->5: diff 1 (OK)
    # Total 1 gap.
    result = sequence_gaps(df, step=1)
    assert result.value == 1

    df = pl.LazyFrame({"id": [1, 3, 5]})
    # 1->3: diff 2 (Gap)
    # 3->5: diff 2 (Gap)
    # Total 2 gaps.
    result = sequence_gaps(df, step=1)
    assert result.value == 2

    # Step 2
    result = sequence_gaps(df, step=2)
    assert result.value == 0  # diffs are 2, not > 2.


def test_timestamp_ordering():
    df = pl.LazyFrame(
        {
            "created_at": [
                datetime(2023, 1, 1, 10, 0),
                datetime(2023, 1, 1, 10, 0),
                datetime(2023, 1, 1, 12, 0),  # Invalid: created > updated
            ],
            "updated_at": [
                datetime(2023, 1, 1, 11, 0),
                datetime(2023, 1, 1, 10, 0),
                datetime(2023, 1, 1, 11, 0),
            ],
        }
    )

    metric = TimestampOrdering()
    result = metric(df)
    assert result.value == 1  # Only the 3rd row is invalid


# data_age_hours tests


def test_data_age_hours_fresh_data():
    """Data less than max_age_hours old should pass."""
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame(
        {
            "timestamp": [
                now - timedelta(hours=1),
                now - timedelta(hours=12),
                now - timedelta(hours=23),
            ]
        }
    )

    result = data_age_hours(df, max_age_hours=24.0)
    assert result.value is not None
    assert result.value < 24.0  # Less than 24 hours old
    assert result.details["is_fresh"] is True
    assert result.details["column_used"] == "timestamp"


def test_data_age_hours_stale_data():
    """Data older than max_age_hours should fail."""
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame(
        {
            "timestamp": [
                now - timedelta(hours=48),
                now - timedelta(hours=72),
                now - timedelta(hours=96),
            ]
        }
    )

    result = data_age_hours(df, max_age_hours=24.0)
    assert result.value is not None
    assert result.value > 24.0  # More than 24 hours old
    assert result.details["is_fresh"] is False


def test_data_age_hours_empty_dataset():
    """Empty dataset should return None."""
    df = pl.LazyFrame({"timestamp": []}, schema={"timestamp": pl.Datetime})

    result = data_age_hours(df, max_age_hours=24.0)
    assert result.value is None
    assert result.error is not None  # Should have an error message


def test_data_age_hours_all_nulls():
    """All null timestamps should return None."""
    df = pl.LazyFrame(
        {"timestamp": [None, None, None]}, schema={"timestamp": pl.Datetime}
    )

    result = data_age_hours(df, max_age_hours=24.0)
    assert result.value is None
    assert "null" in result.error.lower()


def test_data_age_hours_custom_reference_time():
    """Should use custom reference_time when provided."""
    df = pl.LazyFrame(
        {
            "timestamp": [
                datetime(2026, 1, 10, 10, 0, tzinfo=timezone.utc),
                datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc),
            ]
        }
    )

    # Reference time 24 hours after max timestamp
    ref_time = "2026-01-11T12:00:00Z"
    result = data_age_hours(df, max_age_hours=48.0, reference_time=ref_time)

    assert result.value is not None
    assert 23.9 < result.value < 24.1  # ~24 hours old
    assert result.details["is_fresh"] is True
    assert result.details["reference_time"] == "2026-01-11T12:00:00+00:00"


def test_data_age_hours_future_timestamp():
    """Future timestamps should return negative hours."""
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame(
        {
            "timestamp": [
                now + timedelta(hours=12),  # 12 hours in future
            ]
        }
    )

    result = data_age_hours(df, max_age_hours=24.0)
    assert result.value is not None
    assert result.value < 0  # Negative (future)
    assert result.details["is_fresh"] is True  # Future is "fresh"


def test_data_age_hours_specific_column():
    """Should use specific column when provided."""
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame(
        {
            "created_at": [now - timedelta(hours=100)],
            "updated_at": [now - timedelta(hours=5)],
        }
    )

    # Check created_at (old)
    result1 = data_age_hours(df, max_age_hours=24.0, column="created_at")
    assert result1.value > 24.0
    assert result1.details["column_used"] == "created_at"

    # Check updated_at (fresh)
    result2 = data_age_hours(df, max_age_hours=24.0, column="updated_at")
    assert result2.value < 24.0
    assert result2.details["column_used"] == "updated_at"


def test_data_age_hours_no_temporal_columns():
    """Should return error if no temporal columns exist."""
    df = pl.LazyFrame({"id": [1, 2, 3], "value": ["a", "b", "c"]})

    result = data_age_hours(df, max_age_hours=24.0)
    assert result.value is None
    assert "no temporal columns" in result.error.lower()


def test_data_age_hours_column_not_found():
    """Should return error if specified column doesn't exist."""
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame({"timestamp": [now]})

    result = data_age_hours(df, max_age_hours=24.0, column="nonexistent")
    assert result.value is None
    assert "not found" in result.error.lower()


def test_data_age_hours_invalid_reference_time():
    """Should return error for invalid ISO timestamp."""
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame({"timestamp": [now]})

    result = data_age_hours(df, max_age_hours=24.0, reference_time="invalid-timestamp")
    assert result.value is None
    assert "invalid" in result.error.lower()


class TestSubSecondFrequenciesParse:
    """`parse_duration_string` read `unit = s[-1]` before checking the
    two-character suffixes, so the ms/us/ns branches below it could never be
    reached::

        frequency='5ms'   -> error: invalid literal for int() with base 10: '5m'
        frequency='100us' -> error: invalid literal for int() with base 10: '100u'
        frequency='250ns' -> error: invalid literal for int() with base 10: '250n'

    Three branches written and unreachable, and the failure named integer
    parsing rather than the duration string the user wrote.
    """

    FRAME = pl.LazyFrame(
        {"t": [datetime(2024, 1, 1, 0, 0), datetime(2024, 1, 1, 5, 0)]}
    )

    def _gaps(self, frequency):
        from heldtospec.metrics.temporal import gap_detection

        return gap_detection(self.FRAME, frequency=frequency)

    @pytest.mark.parametrize("frequency", ["5ms", "100us", "250ns"])
    def test_the_sub_second_units_work(self, frequency):
        result = self._gaps(frequency)
        assert result.error is None
        assert result.value == 1

    @pytest.mark.parametrize("frequency", ["1h", "1d", "30s", "15m", "1w"])
    def test_the_units_that_already_worked_still_do(self, frequency):
        """The cases that must not move."""
        assert self._gaps(frequency).error is None

    def test_a_bigger_window_finds_no_gap(self):
        assert self._gaps("1d").value == 0

    @pytest.mark.parametrize("frequency", ["bogus", "xyz", "5x", "hours"])
    def test_a_bad_string_names_itself(self, frequency):
        """'bogus' ends in 'us', so it used to reach int('bog') and complain
        about integer literals."""
        result = self._gaps(frequency)
        assert result.value is None
        assert "Unknown duration format" in result.error
        assert repr(frequency) in result.error


class TestNullsAreNotDuplicateTimestamps:
    """Polars' `unique()` treats nulls as equal, so a column of missing
    timestamps reported duplicates that do not exist. Same root cause as
    Finding 230 in `table_checks.py`."""

    def _duplicates(self, values):
        from heldtospec.metrics.temporal import DuplicateTimestamps

        frame = pl.LazyFrame({"t": values}, schema={"t": pl.Datetime})
        return DuplicateTimestamps()(frame)

    def test_real_duplicates_are_still_counted(self):
        """The case that must not move."""
        result = self._duplicates(
            [datetime(2024, 1, 1), datetime(2024, 1, 1), datetime(2024, 1, 2)]
        )
        assert result.value == 1

    @pytest.mark.parametrize(
        "values",
        [
            [None, None, datetime(2024, 1, 1)],
            [None, None, None],
            [None, None, None, None],
        ],
    )
    def test_nulls_alone_are_not_duplicates(self, values):
        assert self._duplicates(values).value == 0

    def test_nulls_do_not_inflate_a_real_duplicate_count(self):
        values = [None, None, datetime(2024, 1, 1), datetime(2024, 1, 1)]
        result = self._duplicates(values)
        assert result.value == 1
        assert result.details["non_null_count"] == 2
        assert result.details["distinct_count"] == 1

    def test_the_count_never_exceeds_the_non_null_rows(self):
        """The property, stated once."""
        for values in (
            [None] * 5,
            [datetime(2024, 1, 1)] * 4,
            [None, datetime(2024, 1, 1), datetime(2024, 1, 1), None],
        ):
            result = self._duplicates(values)
            assert result.value <= result.details["non_null_count"]


class TestTimestampOrderingCanNameItsColumns:
    """It compared the first two columns in schema order, with no parameters
    registered, so declaring the same data the other way round flipped the
    answer and there was no way to say what was meant."""

    SWAPPED = pl.LazyFrame(
        {"end": [datetime(2024, 1, 2)], "start": [datetime(2024, 1, 1)]}
    )

    def _ordering(self, frame, **kwargs):
        from heldtospec.metrics.temporal import TimestampOrdering

        return TimestampOrdering()(frame, **kwargs)

    def test_schema_order_still_decides_when_nothing_is_named(self):
        """Unchanged behaviour for existing configs - including its wrongness
        on a frame whose columns happen to be declared the other way round."""
        assert self._ordering(self.SWAPPED).value == 1

    def test_naming_the_columns_gives_the_right_answer(self):
        result = self._ordering(self.SWAPPED, start_column="start", end_column="end")
        assert result.value == 0

    def test_the_parameters_are_registered(self):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        parameters = get_metric_metadata("timestamp_ordering").parameters
        assert parameters is not None
        assert {"start_column", "end_column"} <= set(parameters)

    def test_naming_only_one_is_refused(self):
        """Naming one leaves the other to schema order, which is the trap."""
        result = self._ordering(self.SWAPPED, start_column="start")
        assert result.value is None
        assert "both" in result.error

    def test_an_unknown_column_is_named(self):
        result = self._ordering(self.SWAPPED, start_column="nope", end_column="end")
        assert result.value is None
        assert "nope" in result.error

    def test_a_genuine_violation_is_still_counted(self):
        frame = pl.LazyFrame(
            {
                "start": [datetime(2024, 1, 3), datetime(2024, 1, 1)],
                "end": [datetime(2024, 1, 2), datetime(2024, 1, 2)],
            }
        )
        assert self._ordering(frame, start_column="start", end_column="end").value == 1


class TestMaxAgeHoursActuallyGates:
    """Its own docstring said "(for reference, not enforced here)" and meant
    it: 96 hours old with max_age_hours=1.0 returned 96.0, is_fresh False, no
    error, exit 0."""

    FRAME = pl.LazyFrame({"t": [datetime(2020, 1, 1)]})
    REFERENCE = "2020-01-05T00:00:00"

    def _age(self, max_age_hours=None):
        from heldtospec.metrics.temporal import data_age_hours

        return data_age_hours(
            self.FRAME, max_age_hours=max_age_hours, reference_time=self.REFERENCE
        )

    def test_exceeding_a_supplied_bound_is_an_error(self):
        result = self._age(max_age_hours=1.0)
        assert result.error is not None
        assert "96.0" in result.error and "1.0" in result.error

    def test_a_bound_that_is_met_stays_quiet(self):
        result = self._age(max_age_hours=200.0)
        assert result.error is None
        assert result.details["is_fresh"] is True

    def test_omitting_it_keeps_the_reporting_only_behaviour(self):
        """Existing configs must not start failing."""
        result = self._age()
        assert result.error is None
        assert result.value == 96.0

    def test_is_fresh_is_still_measured_against_twenty_four_hours(self):
        from heldtospec.metrics.temporal import DEFAULT_MAX_AGE_HOURS

        result = self._age()
        assert DEFAULT_MAX_AGE_HOURS == 24.0
        assert result.details["is_fresh"] is False
        assert result.details["max_age_hours"] == 24.0

    def test_the_value_is_unchanged_either_way(self):
        assert self._age().value == self._age(max_age_hours=1.0).value == 96.0

    def test_the_registered_default_matches_the_signature(self):
        import inspect

        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.metrics.temporal import data_age_hours
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        declared = get_metric_metadata("data_age_hours").parameters["max_age_hours"]
        signature = inspect.signature(inspect.unwrap(data_age_hours))
        assert declared["default"] == signature.parameters["max_age_hours"].default


class TestNothingToCheckIsAnsweredTheSameWay:
    """Four metrics in this file answered a slice with no columns three
    different ways: 100.0, 0, and None with an error. The first two are claims
    about data that is not there - `min: 100` passed on nothing."""

    def _no_columns(self, name):
        from heldtospec.metrics.temporal import (
            DuplicateTimestamps,
            business_hours_check,
            gap_detection,
            late_arriving_data,
        )

        empty = pl.LazyFrame()
        return {
            "business_hours_check": lambda: business_hours_check(empty),
            "late_arriving_data": lambda: late_arriving_data(
                empty, cutoff_timestamp="2024-01-01T00:00:00"
            ),
            "gap_detection": lambda: gap_detection(empty, frequency="1h"),
            "duplicate_timestamps": lambda: DuplicateTimestamps()(empty),
        }[name]()

    @pytest.mark.parametrize(
        "name",
        [
            "business_hours_check",
            "late_arriving_data",
            "gap_detection",
            "duplicate_timestamps",
        ],
    )
    def test_each_returns_none_with_the_same_message(self, name):
        result = self._no_columns(name)
        assert result.value is None
        assert result.error == "No columns in slice - nothing to check."
