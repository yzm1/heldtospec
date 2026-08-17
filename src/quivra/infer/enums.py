from typing import Any, List, Optional

import polars as pl

MAX_ENUM_CARDINALITY = 50
MAX_ENUM_PERCENTAGE = 0.1  # Unique values must be < 10% of total rows

#: On a small sample the unique percentage is unavoidably high even for a real
#: enum - six rows of "a,a,a,b,b,b" is 33%, well above MAX_ENUM_PERCENTAGE - so
#: a looser bound applies below SMALL_SAMPLE_ROWS. It has to stay well under
#: 1.0: the previous rule waived the percentage test entirely for small
#: samples, which made a fully-unique primary key look categorical:
#:
#:     unique id, 6 rows          -> [1, 2, 3, 4, 5, 6]
#:     unique id, 200 rows        -> None
#:
#: and `contracts/generator.py` then wrote that into a contract as a closed
#: value set, capping the table at six rows forever.
#:
#: 0.8 rather than something tighter: five rows of "A,A,B,A,C" are 60% unique
#: and are plainly categorical, so the bound has to leave room for that. What
#: it must exclude is the column where nothing repeats at all.
SMALL_SAMPLE_ROWS = 100
SMALL_SAMPLE_MAX_PERCENTAGE = 0.8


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

    if (
        series.dtype == pl.Categorical
        or n_unique <= MAX_ENUM_CARDINALITY
        and (
            unique_percentage <= MAX_ENUM_PERCENTAGE
            or (
                count < SMALL_SAMPLE_ROWS
                and unique_percentage <= SMALL_SAMPLE_MAX_PERCENTAGE
            )
        )
    ):
        is_enum = True

    if is_enum:
        # Nulls are not allowed *values*. They came back in the list -
        #
        #     half-null floats, 6 rows -> [None, 1.0, 3.0, 5.0]
        #
        # which contradicts the `nullable` / `null_percentage` fields that
        # describe the same column, and would have an `allowed_values` check
        # asserting that null is permitted.
        values = [v for v in series.unique().to_list() if v is not None]
        try:
            return sorted(values)
        except TypeError:
            # Values of mixed or unsortable types.
            return values

    return None
