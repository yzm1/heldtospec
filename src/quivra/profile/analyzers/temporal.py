from datetime import datetime

import polars as pl

from quivra.profile.models import TemporalStats


def analyze_temporal(series: pl.Series) -> TemporalStats:
    clean = series.drop_nulls()

    if clean.len() == 0:
        return TemporalStats(min="", max="", range_days=0.0)

    min_val = clean.min()
    max_val = clean.max()

    range_days = 0.0
    if min_val is not None and max_val is not None:
        # Assuming datetime or date
        try:
            diff = max_val - min_val
            range_days = diff.total_seconds() / 86400.0
        except Exception:
            pass

    return TemporalStats(min=str(min_val), max=str(max_val), range_days=range_days)
