from datetime import datetime, timedelta

import polars as pl
import pytest

from metrics.validity_checks import (
    AllowedValues,
    ForbiddenValues,
    FutureDateCheck,
    LeadingTrailingWhitespace,
    StringLengthRange,
    ValueRange,
)
from quivra.metric_result import MetricResult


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
