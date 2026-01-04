from datetime import datetime, time

import polars as pl
import pytest

from metrics.temporal import (
    DuplicateTimestamps,
    TimestampOrdering,
    business_hours_check,
    gap_detection,
    sequence_gaps,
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

from datetime import datetime, timedelta

import polars as pl
import pytest

from metrics.temporal import gap_detection


def test_gap_detection_no_gaps():
    start = datetime(2023, 1, 1, 10, 0, 0)
    # 1 hour intervals
    dates = [start + timedelta(hours=i) for i in range(5)]
    df = pl.LazyFrame({"ts": dates})

    # Expected 1h, tolerance 0
    result = gap_detection(df, frequency="1h")
    assert result.value == 0


def test_gap_detection_with_gaps():
    start = datetime(2023, 1, 1, 10, 0, 0)
    # 0, 1, 3, 4 (Gap between 1 and 3)
    dates = [start + timedelta(hours=i) for i in [0, 1, 3, 4]]
    df = pl.LazyFrame({"ts": dates})

    result = gap_detection(df, frequency="1h")
    # Diff between 1 and 3 is 2h > 1h. One gap.
    assert result.value == 1


def test_gap_detection_tolerance():
    start = datetime(2023, 1, 1, 10, 0, 0)
    # 0, 1h5m, 2h10m
    # Diff 1h5m.
    dates = [
        start,
        start + timedelta(hours=1, minutes=5),
        start + timedelta(hours=2, minutes=10),
    ]
    df = pl.LazyFrame({"ts": dates})

    # Freq 1h. Diff 1h5m > 1h. Gap count 2 without tolerance.
    result_strict = gap_detection(df, frequency="1h")
    assert result_strict.value == 2

    # With tolerance 10m. 1h5m <= 1h10m. No gaps.
    result_tol = gap_detection(df, frequency="1h", tolerance="10m")
    assert result_tol.value == 0


def test_gap_detection_dates():
    start = datetime(2023, 1, 1).date()
    # 0, 1, 3 (Gap of 2 days)
    dates = [start + timedelta(days=i) for i in [0, 1, 3]]
    df = pl.LazyFrame({"dt": dates})

    result = gap_detection(df, frequency="1d")
    assert result.value == 1


def test_gap_detection_invalid_col():
    df = pl.LazyFrame({"a": [1, 2, 3]})
    result = gap_detection(df, frequency="1h")
    assert result.value is None
    assert "not a Datetime" in result.error
