import polars as pl
import pytest

from metrics.schema_checks import (
    ColumnExistence,
    NoExtraColumns,
    RowCountRange,
    SchemaMatch,
)


def test_schema_match_success():
    df = pl.LazyFrame({"col1": [1, 2, 3], "col2": ["a", "b", "c"]})
    # Polars infers Int64 and Utf8 (or String)

    metric = SchemaMatch()
    result = metric(df, expected_schema={"col1": "Int64", "col2": "Utf8"})

    if result.value == 0.0:
        print(result.details)

    assert result.value == 1.0


def test_schema_match_failure_type():
    df = pl.LazyFrame(
        {
            "col1": [1.0, 2.0, 3.0],  # Float64
            "col2": ["a", "b", "c"],
        }
    )

    metric = SchemaMatch()
    result = metric(df, expected_schema={"col1": "Int64"})

    assert result.value == 0.0
    assert "type_mismatches" in result.details
    assert any("expected int64" in m for m in result.details["type_mismatches"])


def test_schema_match_failure_missing():
    df = pl.LazyFrame({"col1": [1, 2, 3]})

    metric = SchemaMatch()
    result = metric(df, expected_schema={"col2": "Utf8"})

    assert result.value == 0.0
    assert "missing_columns" in result.details
    assert "col2" in result.details["missing_columns"]


def test_column_existence_success():
    df = pl.LazyFrame({"col1": [1], "col2": [2]})
    metric = ColumnExistence()
    result = metric(df, required_columns=["col1", "col2"])
    assert result.value == 1.0


def test_column_existence_failure():
    df = pl.LazyFrame({"col1": [1]})
    metric = ColumnExistence()
    result = metric(df, required_columns=["col1", "col2"])
    assert result.value == 0.0
    assert "missing_columns" in result.details
    assert "col2" in result.details["missing_columns"]


def test_no_extra_columns_success():
    df = pl.LazyFrame({"col1": [1], "col2": [2]})
    metric = NoExtraColumns()
    result = metric(df, allowed_columns=["col1", "col2", "col3"])
    assert result.value == 0


def test_no_extra_columns_failure():
    df = pl.LazyFrame({"col1": [1], "col2": [2], "extra": [3]})
    metric = NoExtraColumns()
    result = metric(df, allowed_columns=["col1", "col2"])
    assert result.value == 1
    assert "extra_columns" in result.details
    assert "extra" in result.details["extra_columns"]


def test_row_count_range():
    df = pl.LazyFrame({"a": [1, 2, 3, 4, 5]})
    metric = RowCountRange()

    # Valid
    assert metric(df, min_rows=1, max_rows=10).value == 0
    assert metric(df, min_rows=5).value == 0
    assert metric(df, max_rows=5).value == 0

    # Invalid min
    res = metric(df, min_rows=6)
    assert res.value == 1
    assert res.details["actual_rows"] == 5

    # Invalid max
    res = metric(df, max_rows=4)
    assert res.value == 1
    assert res.details["actual_rows"] == 5
