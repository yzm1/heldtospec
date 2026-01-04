import polars as pl
import pytest

from metrics.table_checks import column_order_check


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
