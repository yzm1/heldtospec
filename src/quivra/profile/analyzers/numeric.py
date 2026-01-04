import polars as pl

from quivra.profile.models import NumericStats


def analyze_numeric(series: pl.Series) -> NumericStats:
    # Filter nulls for stats
    clean = series.drop_nulls()

    if clean.len() == 0:
        return NumericStats(
            min=0.0,
            max=0.0,
            mean=0.0,
            std=0.0,
            q25=0.0,
            median=0.0,
            q75=0.0,
            zeros=0,
            negatives=0,
        )

    min_val = clean.min()
    max_val = clean.max()
    mean_val = clean.mean()
    std_val = clean.std()

    # Quantiles
    q25 = clean.quantile(0.25)
    median = clean.median()
    q75 = clean.quantile(0.75)

    zeros = (clean == 0).sum()
    negatives = (clean < 0).sum()

    # Histogram (simple binning)
    # Polars doesn't have a direct histogram to dict, so we can skip or implement simple one
    # For now, skip histogram to keep it simple/fast

    return NumericStats(
        min=float(min_val) if min_val is not None else 0.0,
        max=float(max_val) if max_val is not None else 0.0,
        mean=float(mean_val) if mean_val is not None else 0.0,
        std=float(std_val) if std_val is not None else 0.0,
        q25=float(q25) if q25 is not None else 0.0,
        median=float(median) if median is not None else 0.0,
        q75=float(q75) if q75 is not None else 0.0,
        zeros=int(zeros),
        negatives=int(negatives),
    )
