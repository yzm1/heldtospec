import polars as pl
import pytest

from metrics.table_checks import PrimaryKeyValid, column_order_check


def test_column_order_check_strict_success():
    df = pl.LazyFrame({"a": [1], "b": [2], "c": [3]})
    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=True)
    assert result.value == 100.0


def test_column_order_check_strict_fail_order():
    df = pl.LazyFrame({"a": [1], "c": [3], "b": [2]})
    # Polars creation order might be preserved or not depending on dict iteration,
    # but usually it is. Let's assume it is for this test or use select to force it.
    df = df.select(["a", "c", "b"])

    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=True)
    assert result.value == 0.0
    assert "mismatch" in result.error


def test_column_order_check_strict_fail_missing():
    df = pl.LazyFrame({"a": [1], "b": [2]})
    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=True)
    assert result.value == 0.0


def test_column_order_check_strict_fail_extra():
    df = pl.LazyFrame({"a": [1], "b": [2], "c": [3], "d": [4]})
    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=True)
    assert result.value == 0.0


def test_column_order_check_non_strict_success():
    # Extra columns allowed, but relative order of a,b,c must be correct
    df = pl.LazyFrame({"x": [0], "a": [1], "b": [2], "y": [9], "c": [3]})
    df = df.select(["x", "a", "b", "y", "c"])

    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=False)
    assert result.value == 100.0


def test_column_order_check_non_strict_fail():
    # Relative order wrong
    df = pl.LazyFrame({"a": [1], "c": [3], "b": [2]})
    df = df.select(["a", "c", "b"])

    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=False)
    assert result.value == 0.0


def test_column_order_check_non_strict_missing_ok():
    # If a column is missing, it just checks relative order of present ones
    df = pl.LazyFrame({"a": [1], "c": [3]})
    df = df.select(["a", "c"])

    # Expected a, b, c. Present a, c. Order a->c is correct.
    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=False)
    assert result.value == 100.0


def test_primary_key_valid_success():
    df = pl.LazyFrame({"id": [1, 2, 3], "val": ["a", "b", "c"]})
    metric = PrimaryKeyValid()
    result = metric(df, key_columns=["id"])
    assert result.value == 0


def test_primary_key_valid_composite_success():
    df = pl.LazyFrame({"id1": [1, 1, 2], "id2": [1, 2, 1], "val": ["a", "b", "c"]})
    metric = PrimaryKeyValid()
    result = metric(df, key_columns=["id1", "id2"])
    assert result.value == 0


def test_primary_key_valid_nulls():
    df = pl.LazyFrame({"id": [1, None, 3], "val": ["a", "b", "c"]})
    metric = PrimaryKeyValid()
    result = metric(df, key_columns=["id"])
    assert result.value == 1
    assert result.details["null_count"] == 1


def test_primary_key_valid_duplicates():
    df = pl.LazyFrame({"id": [1, 1, 3], "val": ["a", "b", "c"]})
    metric = PrimaryKeyValid()
    result = metric(df, key_columns=["id"])
    # 3 rows total, 2 unique (1, 3). Duplicates = 1.
    assert result.value == 1
    assert result.details["duplicate_count"] == 1


def test_primary_key_valid_both():
    df = pl.LazyFrame({"id": [1, 1, None], "val": ["a", "b", "c"]})
    metric = PrimaryKeyValid()
    result = metric(df, key_columns=["id"])
    # Nulls: 1 (row 3)
    # Duplicates: Total 3. Unique (1, None).
    # Wait, Polars unique() includes None as a value.
    # So unique values are {1, None}. Count is 2.
    # Duplicates = 3 - 2 = 1.
    # Total invalid = 1 (null) + 1 (duplicate) = 2.
    assert result.value == 2
    assert result.details["null_count"] == 1
    assert result.details["duplicate_count"] == 1
