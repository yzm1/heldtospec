import polars as pl
import pytest

from quivra.infer.completeness import analyze_completeness
from quivra.infer.dtype_mapper import map_polars_dtype
from quivra.infer.enums import analyze_categorical
from quivra.infer.ranges import analyze_numeric_range, analyze_string_length


def test_analyze_completeness():
    s = pl.Series([1, None, 3])
    pct, nullable = analyze_completeness(s)
    assert pct == 1 / 3
    assert nullable is True

    s2 = pl.Series([1, 2, 3])
    pct, nullable = analyze_completeness(s2)
    assert pct == 0.0
    assert (
        nullable is False
    )  # But wait, analyze_completeness returns (pct, nullable based on presence)


def test_analyze_numeric_range():
    s = pl.Series([1, 2, 3, 4, 5])
    min_v, max_v, mean, std = analyze_numeric_range(s)
    assert min_v == 1
    assert max_v == 5
    assert mean == 3.0

    s_null = pl.Series([None, None])
    # Polars min/max on all nulls returns None
    min_v, max_v, _, _ = analyze_numeric_range(s_null)
    assert min_v is None


def test_analyze_enums():
    s = pl.Series(["A", "A", "B", "A", "C"])
    allowed = analyze_categorical(s)
    assert sorted(allowed) == ["A", "B", "C"]

    # High cardinality
    s_high = pl.Series([str(i) for i in range(100)])
    allowed = analyze_categorical(s_high)
    assert allowed is None


def test_map_polars_dtype():
    assert map_polars_dtype(pl.Int64) == "integer"
    assert map_polars_dtype(pl.Utf8) == "string"
    assert map_polars_dtype(pl.Categorical) == "categorical"
