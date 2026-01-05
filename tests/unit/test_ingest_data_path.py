import polars as pl
import pytest

from quivra.ingest.utils import _apply_data_path


def test_apply_data_path_simple():
    """Test simple struct navigation."""
    data = {"a": {"b": 1}}
    df = pl.DataFrame([data])
    lf = df.lazy()

    result = _apply_data_path(lf, "a.b").collect()
    assert result.columns == ["b"]
    assert result["b"][0] == 1


def test_apply_data_path_list_explode():
    """Test navigating to a list of structs and exploding."""
    data = {"results": {"items": [{"val": 1}, {"val": 2}]}}
    df = pl.DataFrame([data])
    lf = df.lazy()

    result = _apply_data_path(lf, "results.items").collect()
    assert result.shape == (2, 1)
    assert "val" in result.columns
    assert result["val"].to_list() == [1, 2]


def test_apply_data_path_invalid():
    """Test invalid path returns original frame."""
    data = {"a": 1}
    df = pl.DataFrame([data])
    lf = df.lazy()

    result = _apply_data_path(lf, "b.c").collect()
    assert result.equals(df)


def test_apply_data_path_empty_list():
    """Test empty list handling."""
    data = {"items": []}
    df = pl.DataFrame([data], schema={"items": pl.List(pl.Struct({"val": pl.Int64}))})
    lf = df.lazy()

    result = _apply_data_path(lf, "items").collect()
    # Should be empty but have the columns from the struct if possible, or just empty
    # If list is empty, explode results in 0 rows.
    assert result.height == 0
    assert "val" in result.columns
