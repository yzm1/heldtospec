from typing import Any, List, Optional

import polars as pl

MAX_ENUM_CARDINALITY = 50
MAX_ENUM_PERCENTAGE = 0.1  # Unique values must be < 10% of total rows


def analyze_categorical(series: pl.Series) -> list[Any] | None:
    """
    Detects if a column is categorical (enum-like).
    Returns list of allowed values if categorical, else None.
    """
    n_unique = series.n_unique()
    count = len(series)

    if count == 0:
        return None

    unique_percentage = n_unique / count

    # If cardinality is small enough and percentage is low enough
    # OR if it's a boolean or explicit Categorical type
    is_enum = False

    if series.dtype == pl.Boolean:
        return [True, False]  # Or just current values?

    if series.dtype == pl.Categorical:
        is_enum = True
    elif n_unique <= MAX_ENUM_CARDINALITY and (
        unique_percentage <= MAX_ENUM_PERCENTAGE or count < 100
    ):
        # If data is small (<100 rows), percentage might be high (e.g. 10 rows, 5 unique).
        # We check absolute cardinality mainly.
        is_enum = True

    if is_enum:
        # Get unique values, sorted
        try:
            return sorted(series.unique().to_list())
        except TypeError:
            # If values differ in types or not sortable
            return series.unique().to_list()

    return None
