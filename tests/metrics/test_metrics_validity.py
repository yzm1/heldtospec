from datetime import datetime, timedelta

import polars as pl
import pytest

from quivra.metric_result import MetricResult
from quivra.metrics.validity_checks import (
    AllowedValues,
    ForbiddenValues,
    FutureDateCheck,
    LeadingTrailingWhitespace,
    StringLengthRange,
    ValueRange,
    monotonic_check,
)


def test_value_range():
    df = pl.LazyFrame({"a": [1, 5, 10, 15, 20]})
    metric = ValueRange()

    # Test min only
    result = metric(df, min_value=5)
    assert result.value == 1  # 1 is < 5

    # Test max only
    result = metric(df, max_value=15)
    assert result.value == 1  # 20 is > 15

    # Test range
    result = metric(df, min_value=5, max_value=15)
    assert result.value == 2  # 1 and 20 are out of range

    # Test no range
    result = metric(df)
    assert result.value == 0


def test_allowed_values():
    df = pl.LazyFrame({"a": ["A", "B", "C", "D"]})
    metric = AllowedValues()

    result = metric(df, values=["A", "B"])
    assert result.value == 2  # C and D are invalid


def test_forbidden_values():
    df = pl.LazyFrame({"a": ["A", "B", "C", "D"]})
    metric = ForbiddenValues()

    result = metric(df, values=["A", "B"])
    assert result.value == 2  # A and B are invalid


def test_string_length_range():
    df = pl.LazyFrame({"a": ["a", "bb", "ccc", "dddd", "eeeee"]})
    metric = StringLengthRange()

    # Test min
    result = metric(df, min_length=3)
    assert result.value == 2  # "a", "bb"

    # Test max
    result = metric(df, max_length=3)
    assert result.value == 2  # "dddd", "eeeee"

    # Test range
    result = metric(df, min_length=2, max_length=4)
    assert result.value == 2  # "a" (1), "eeeee" (5)


def test_leading_trailing_whitespace():
    df = pl.LazyFrame({"a": ["clean", " leading", "trailing ", " both ", "  double  "]})
    metric = LeadingTrailingWhitespace()

    result = metric(df)
    assert result.value == 4  # All except "clean"


def test_future_date_check():
    now = datetime.now()
    future = now + timedelta(days=1)
    past = now - timedelta(days=1)

    df = pl.LazyFrame({"d": [now, future, past]})
    metric = FutureDateCheck()

    # Test with default (now)
    # future is > now (invalid)
    # now is not > now (valid)
    # past is < now (valid)
    # So 1 invalid
    result = metric(df)
    assert result.value == 1

    # Test with explicit reference date
    # Set ref to future + 1 day
    ref = future + timedelta(days=1)
    result = metric(df, reference_date=ref)
    assert result.value == 0  # All are before ref

    # Set ref to past
    result = metric(df, reference_date=past)
    assert result.value == 2  # now and future are > past


def test_monotonic_check_increasing():
    df = pl.LazyFrame({"a": [1, 2, 3, 4, 5]})
    result = monotonic_check(df, direction="increasing", strict=True)
    assert result.value == 0

    df = pl.LazyFrame({"a": [1, 2, 2, 3]})
    result = monotonic_check(df, direction="increasing", strict=True)
    assert result.value == 1  # 2->2 is not strictly increasing

    result = monotonic_check(df, direction="increasing", strict=False)
    assert result.value == 0  # 2->2 is non-decreasing

    df = pl.LazyFrame({"a": [1, 3, 2, 4]})
    result = monotonic_check(df, direction="increasing", strict=True)
    assert result.value == 1  # 3->2 is decreasing


def test_monotonic_check_decreasing():
    df = pl.LazyFrame({"a": [5, 4, 3, 2, 1]})
    result = monotonic_check(df, direction="decreasing", strict=True)
    assert result.value == 0

    df = pl.LazyFrame({"a": [5, 4, 4, 3]})
    result = monotonic_check(df, direction="decreasing", strict=True)
    assert result.value == 1  # 4->4 is not strictly decreasing

    result = monotonic_check(df, direction="decreasing", strict=False)
    assert result.value == 0  # 4->4 is non-increasing
from quivra.metrics.validity_checks import date_format_consistency


def test_date_format_consistency_valid():
    df = pl.LazyFrame({"date": ["2023-01-01", "2023-01-02"]})
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value == 100.0


def test_date_format_consistency_invalid():
    df = pl.LazyFrame({"date": ["2023-01-01", "01/02/2023"]})
    # 1 valid, 1 invalid
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value == 50.0


def test_date_format_consistency_mixed_nulls():
    df = pl.LazyFrame({"date": ["2023-01-01", None, "invalid"]})
    # Total non-null: 2. Valid: 1.
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value == 50.0


def test_date_format_consistency_datetime():
    df = pl.LazyFrame({"ts": ["2023-01-01 10:00:00", "2023-01-01 11:00:00"]})
    result = date_format_consistency(df, format="%Y-%m-%d %H:%M:%S")
    assert result.value == 100.0


def test_date_format_consistency_wrong_type():
    df = pl.LazyFrame({"num": [1, 2]})
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value is None
