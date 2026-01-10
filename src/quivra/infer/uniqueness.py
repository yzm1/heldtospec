import polars as pl


def analyze_uniqueness(series: pl.Series) -> float:
    """
    Returns unique percentage (0.0 - 1.0).
    """
    total = len(series)
    if total == 0:
        return 0.0

    n_unique = series.n_unique()
    return n_unique / total
