import polars as pl
import pytest

from quivra.diff.schema import compare_schemas
from quivra.diff.stats import compare_stats


def test_schema_diff_identical():
    df1 = pl.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    df2 = pl.DataFrame({"a": [3, 4], "b": ["z", "w"]})

    diff = compare_schemas(df1, df2)
    assert not diff.has_changes
    assert not diff.added_columns
    assert not diff.removed_columns
    assert not diff.type_changes


def test_schema_diff_changes():
    df1 = pl.DataFrame({"a": [1], "b": ["x"]})
    df2 = pl.DataFrame({"a": [1], "c": [1.0]})

    diff = compare_schemas(df1, df2)
    assert diff.has_changes
    assert diff.added_columns == ["c"]
    assert diff.removed_columns == ["b"]


def test_schema_diff_type_change():
    df1 = pl.DataFrame({"a": [1]})
    df2 = pl.DataFrame({"a": ["1"]})

    diff = compare_schemas(df1, df2)
    assert diff.has_changes
    assert len(diff.type_changes) == 1
    assert diff.type_changes[0].column == "a"
    # Types might be Int64 vs String or similar, check string representation
    assert "Int" in diff.type_changes[0].old_type
    assert "String" in diff.type_changes[0].new_type


def test_stats_diff_counts():
    df1 = pl.DataFrame({"a": [1, 2]})
    df2 = pl.DataFrame({"a": [1, 2, 3]})

    diff = compare_stats(df1, df2)
    assert diff.old_row_count == 2
    assert diff.new_row_count == 3
    assert diff.row_count_diff == 1
    assert diff.row_count_pct == 50.0


def test_stats_diff_values():
    df1 = pl.DataFrame({"a": [10.0, 10.0]})
    df2 = pl.DataFrame({"a": [20.0, 20.0]})

    diff = compare_stats(df1, df2)
    col_diff = diff.column_diffs["a"]

    # Mean should change from 10 to 20 (+100%)
    mean_stat = next(s for s in col_diff.stats if s.metric == "mean")
    assert mean_stat.old_value == 10.0
    assert mean_stat.new_value == 20.0
    assert mean_stat.pct_change == 100.0
