from typing import Any, Optional, Tuple

import polars as pl


def analyze_numeric_range(
    series: pl.Series,
) -> tuple[Any | None, Any | None, float | None, float | None]:
    """
    Analyzes numeric properties.
    Returns: (min_value, max_value, mean, stddev)
    """
    if series.dtype not in (
        pl.Int8,
        pl.Int16,
        pl.Int32,
        pl.Int64,
        pl.UInt8,
        pl.UInt16,
        pl.UInt32,
        pl.UInt64,
        pl.Float32,
        pl.Float64,
    ):
        return None, None, None, None

    min_val = series.min()
    max_val = series.max()
    mean_val = series.mean()
    std_val = series.std() if len(series) > 1 else 0.0

    return min_val, max_val, mean_val, std_val


def analyze_string_length(series: pl.Series) -> tuple[int | None, int | None]:
    """
    Analyzes string lengths.
    Returns: (min_length, max_length)
    """
    if series.dtype not in (pl.Utf8, pl.String):
        return None, None

    lengths = (
        series.str.len_bytes()
    )  # Or len_chars? len_bytes is faster and usually what we want for storage.
    # But for validation often chars. Let's use len_chars if available or default.
    # Polars uses `.str.len_chars()` in newer versions.

    try:
        lengths = series.str.len_chars()
    except AttributeError:
        lengths = series.str.lengths()  # older polars

    min_len = lengths.min()
    max_len = lengths.max()

    return min_len, max_len
