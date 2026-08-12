import polars as pl
import pytest

from quivra.metrics.cross_table import composite_key_unique


def test_composite_key_unique_basic():
    # Unique case
    df = pl.LazyFrame({"a": [1, 2, 3], "b": [1, 2, 3]})
    result = composite_key_unique(df, columns=["a", "b"])
    assert result.value == 0
    assert result.details["total_rows"] == 3
    assert result.details["unique_rows"] == 3


def test_composite_key_unique_with_duplicates():
    # Duplicate (1, 1)
    df = pl.LazyFrame({"a": [1, 2, 3, 1], "b": [1, 2, 3, 1]})
    result = composite_key_unique(df, columns=["a", "b"])
    assert result.value == 1
    assert result.details["total_rows"] == 4
    assert result.details["unique_rows"] == 3


def test_composite_key_unique_partial_duplicates():
    # (1, 1) and (1, 2) are distinct.
    df = pl.LazyFrame({"a": [1, 1, 2], "b": [1, 2, 2]})
    result = composite_key_unique(df, columns=["a", "b"])
    assert result.value == 0


def test_composite_key_unique_ignore_nulls():
    # (1, null), (1, null) -> duplicates if not ignored.
    df = pl.LazyFrame({"a": [1, 1, 2], "b": [None, None, 2]})

    # Default: nulls are values, so (1, null) == (1, null) -> duplicate
    result = composite_key_unique(df, columns=["a", "b"], ignore_nulls=False)
    assert result.value == 1

    # Ignore nulls: rows with nulls are dropped. Only (2, 2) remains.
    result = composite_key_unique(df, columns=["a", "b"], ignore_nulls=True)
    assert result.value == 0
    assert result.details["total_rows"] == 1  # Only 1 row remains after drop_nulls


def test_composite_key_unique_missing_columns():
    df = pl.LazyFrame({"a": [1]})
    result = composite_key_unique(df, columns=["a", "b"])
    assert result.value is None
    assert "Missing columns" in result.error
