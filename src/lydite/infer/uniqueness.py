import polars as pl


def analyze_uniqueness(series: pl.Series) -> float:
    """Fraction of distinct values among the non-null ones, 0.0 - 1.0.

    This used to be `series.n_unique() / len(series)`, which is a different
    quantity from the one `column_uniqueness_percentage` reports: that metric
    decrements the null stratum out of `n_unique()` and divides by the *non-null*
    count (`metrics/basic_stats.py`). The two agree whenever every value is
    distinct, which is why the disagreement went unnoticed - but not otherwise:

        [1, 1, None]          metric  50.0%   inference 66.7%
        [1, 1, 1, None, None] metric  33.3%   inference 40.0%

    `infer/generator.py` writes `column_uniqueness_percentage: {min: ratio*100}`
    for any column scoring above 0.99, so the mismatch is reachable exactly where
    it matters - at the boundary where a column is judged a key candidate. With
    120 rows, one duplicate and one null, inference scored 0.9917 and wrote
    `min: 99.17` while the metric reports 99.16: a generated config that fails on
    the data it was generated from.

    Nulls are excluded from both halves here, so the two now agree by
    construction.
    """
    non_null = series.drop_nulls()
    total = len(non_null)
    if total == 0:
        return 0.0

    return non_null.n_unique() / total
