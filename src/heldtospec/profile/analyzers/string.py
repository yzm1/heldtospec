from typing import cast

import polars as pl

from heldtospec.profile.models import StringStats
from heldtospec.profile.patterns import detect_patterns


def analyze_string(series: pl.Series) -> StringStats:
    clean = series.drop_nulls()

    if clean.len() == 0:
        return StringStats(min_length=0, max_length=0, avg_length=0.0, distinct_count=0)

    # Profile human-visible string length. Byte length made a one-character
    # value such as "é" report 2 and an emoji report 4.
    lengths = clean.str.len_chars()
    min_len = lengths.min()
    max_len = lengths.max()
    avg_len = lengths.mean()

    distinct_count = clean.n_unique()

    # Top values
    top_counts = clean.value_counts(sort=True).head(5)
    top_values = {str(row[series.name]): row["count"] for row in top_counts.to_dicts()}

    # Pattern detection
    patterns = detect_patterns(clean)

    return StringStats(
        min_length=cast(int, min_len) if min_len is not None else 0,
        max_length=cast(int, max_len) if max_len is not None else 0,
        avg_length=cast(float, avg_len) if avg_len is not None else 0.0,
        distinct_count=distinct_count,
        top_values=top_values,
        patterns=patterns,
    )
