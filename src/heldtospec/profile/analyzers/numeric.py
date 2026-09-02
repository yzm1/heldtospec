from decimal import Decimal

import polars as pl

from heldtospec.profile.models import NumericStats


def _as_float(value: object | None) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float, Decimal)):
        return float(value)
    raise TypeError(f"Expected a numeric profile scalar, got {type(value).__name__}")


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
        min=_as_float(min_val),
        max=_as_float(max_val),
        mean=_as_float(mean_val),
        std=_as_float(std_val),
        q25=_as_float(q25),
        median=_as_float(median),
        q75=_as_float(q75),
        zeros=int(zeros),
        negatives=int(negatives),
    )
