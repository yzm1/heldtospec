from typing import Any, Dict

import polars as pl

from quivra.diff.models import ColumnStatsDiff, NumericStatDiff, StatsDiff


def _calculate_col_stats(df: pl.DataFrame, col: str) -> dict[str, float]:
    stats = {}
    dtype = df.schema[col]

    # Null count
    null_count = df[col].null_count()
    stats["null_count"] = null_count

    if dtype.is_numeric():
        stats["min"] = df[col].min()
        stats["max"] = df[col].max()
        stats["mean"] = df[col].mean()
        stats["std"] = df[col].std()

    return stats


def compare_stats(df1: pl.DataFrame, df2: pl.DataFrame) -> StatsDiff:
    count1 = df1.height
    count2 = df2.height
    diff = count2 - count1
    pct = (diff / count1 * 100) if count1 > 0 else 0.0

    col_diffs = {}

    common_cols = set(df1.columns).intersection(set(df2.columns))

    for col in common_cols:
        s1 = _calculate_col_stats(df1, col)
        s2 = _calculate_col_stats(df2, col)

        stat_diffs = []
        for key in s1:
            if key in s2:
                v1 = s1[key]
                v2 = s2[key]

                if v1 is None or v2 is None:
                    continue

                # Calculate pct change
                if v1 == 0:
                    p_change = 0.0 if v2 == 0 else 100.0  # Edge case
                else:
                    p_change = (v2 - v1) / v1 * 100

                # Only record if there is a difference (or maybe always?)
                # Let's record if diff is non-negligible
                if abs(v1 - v2) > 1e-9:
                    stat_diffs.append(NumericStatDiff(key, v1, v2, p_change))

        if stat_diffs:
            col_diffs[col] = ColumnStatsDiff(column=col, stats=stat_diffs)

    return StatsDiff(
        old_row_count=count1,
        new_row_count=count2,
        row_count_diff=diff,
        row_count_pct=pct,
        column_diffs=col_diffs,
    )
