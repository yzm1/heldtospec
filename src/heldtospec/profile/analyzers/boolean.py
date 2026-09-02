import polars as pl

from heldtospec.profile.models import BooleanStats


def analyze_boolean(series: pl.Series) -> BooleanStats:
    clean = series.drop_nulls()

    true_count = clean.sum()
    false_count = clean.len() - true_count

    return BooleanStats(true_count=int(true_count), false_count=int(false_count))
