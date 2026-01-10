from datetime import datetime, time, timedelta, timezone

import polars as pl
import pytest

from metrics.temporal import (
    DuplicateTimestamps,
    TimestampOrdering,
    business_hours_check,
    freshness_check,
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


# freshness_check tests


def test_freshness_check_fresh_data():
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

    result = freshness_check(df, max_age_hours=24.0)
    assert result.value is not None
    assert result.value < 24.0  # Less than 24 hours old
    assert result.details["is_fresh"] is True
    assert result.details["column_used"] == "timestamp"


def test_freshness_check_stale_data():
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

    result = freshness_check(df, max_age_hours=24.0)
    assert result.value is not None
    assert result.value > 24.0  # More than 24 hours old
    assert result.details["is_fresh"] is False


def test_freshness_check_empty_dataset():
    """Empty dataset should return None."""
    df = pl.LazyFrame({"timestamp": []}, schema={"timestamp": pl.Datetime})

    result = freshness_check(df, max_age_hours=24.0)
    assert result.value is None
    assert result.error is not None  # Should have an error message


def test_freshness_check_all_nulls():
    """All null timestamps should return None."""
    df = pl.LazyFrame(
        {"timestamp": [None, None, None]}, schema={"timestamp": pl.Datetime}
    )

    result = freshness_check(df, max_age_hours=24.0)
    assert result.value is None
    assert "null" in result.error.lower()


def test_freshness_check_custom_reference_time():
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
    result = freshness_check(df, max_age_hours=48.0, reference_time=ref_time)

    assert result.value is not None
    assert 23.9 < result.value < 24.1  # ~24 hours old
    assert result.details["is_fresh"] is True
    assert result.details["reference_time"] == "2026-01-11T12:00:00+00:00"


def test_freshness_check_future_timestamp():
    """Future timestamps should return negative hours."""
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame(
        {
            "timestamp": [
                now + timedelta(hours=12),  # 12 hours in future
            ]
        }
    )

    result = freshness_check(df, max_age_hours=24.0)
    assert result.value is not None
    assert result.value < 0  # Negative (future)
    assert result.details["is_fresh"] is True  # Future is "fresh"


def test_freshness_check_specific_column():
    """Should use specific column when provided."""
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame(
        {
            "created_at": [now - timedelta(hours=100)],
            "updated_at": [now - timedelta(hours=5)],
        }
    )

    # Check created_at (old)
    result1 = freshness_check(df, max_age_hours=24.0, column="created_at")
    assert result1.value > 24.0
    assert result1.details["column_used"] == "created_at"

    # Check updated_at (fresh)
    result2 = freshness_check(df, max_age_hours=24.0, column="updated_at")
    assert result2.value < 24.0
    assert result2.details["column_used"] == "updated_at"


def test_freshness_check_no_temporal_columns():
    """Should return error if no temporal columns exist."""
    df = pl.LazyFrame({"id": [1, 2, 3], "value": ["a", "b", "c"]})

    result = freshness_check(df, max_age_hours=24.0)
    assert result.value is None
    assert "no temporal columns" in result.error.lower()


def test_freshness_check_column_not_found():
    """Should return error if specified column doesn't exist."""
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame({"timestamp": [now]})

    result = freshness_check(df, max_age_hours=24.0, column="nonexistent")
    assert result.value is None
    assert "not found" in result.error.lower()


def test_freshness_check_invalid_reference_time():
    """Should return error for invalid ISO timestamp."""
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame({"timestamp": [now]})

    result = freshness_check(df, max_age_hours=24.0, reference_time="invalid-timestamp")
    assert result.value is None
    assert "invalid" in result.error.lower()
