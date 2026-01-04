from datetime import datetime, time

import polars as pl
import pytest

from metrics.temporal import (
    DuplicateTimestamps,
    TimestampOrdering,
    business_hours_check,
)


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
