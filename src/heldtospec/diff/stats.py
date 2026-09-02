import math
from decimal import Decimal

import polars as pl

from heldtospec.diff.models import ColumnStatsDiff, NumericStatDiff, StatsDiff


def _calculate_col_stats(df: pl.DataFrame, col: str) -> dict[str, float]:
    stats: dict[str, float] = {}
    dtype = df.schema[col]

    # Null count
    null_count = df[col].null_count()
    stats["null_count"] = float(null_count)

    if dtype.is_numeric():
        for name, value in (
            ("min", df[col].min()),
            ("max", df[col].max()),
            ("mean", df[col].mean()),
            ("std", df[col].std()),
        ):
            if isinstance(value, int | float | Decimal):
                stats[name] = float(value)

    return stats


def compare_stats(df1: pl.DataFrame, df2: pl.DataFrame) -> StatsDiff:
    count1 = df1.height
    count2 = df2.height
    diff = count2 - count1
    pct = (diff / count1 * 100) if count1 > 0 else 0.0

    col_diffs = {}

    # Iterate in the old frame's column order, not set order. Iterating a set
    # of strings is arbitrary *and varies between processes* (hash
    # randomisation), so the same two files diffed twice listed their columns
    # differently every time:
    #
    #   col_0,col_3,col_2,col_4,col_1,col_7,col_6,col_5
    #   col_0,col_6,col_7,col_5,col_4,col_3,col_2,col_1
    #   col_1,col_0,col_3,col_2,col_6,col_5,col_4,col_7
    #
    # For a diff tool that is worse than untidy: `--format json` emitted its
    # keys in a new order each run, so committing a diff or comparing two of
    # them showed changes that were not there.
    new_cols = set(df2.columns)
    common_cols = [col for col in df1.columns if col in new_cols]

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

                # Percentage change from a zero baseline is undefined, and
                # reporting a flat 100.0 for it made three different changes
                # indistinguishable:
                #
                #   0 -> 1         pct_change=100.0
                #   0 -> 1000000   pct_change=100.0
                #   1 -> 2         pct_change=100.0
                #
                # so "mean +100.00%" could mean the mean doubled or that it
                # went from nothing to a million. Infinity is the honest answer;
                # the JSON path already renders non-finite values as the
                # quoted "Infinity" token rather than emitting invalid JSON.
                if v1 == 0:
                    p_change = 0.0 if v2 == 0 else math.copysign(math.inf, v2)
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
