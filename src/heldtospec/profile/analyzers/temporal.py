from datetime import date, datetime, time

import polars as pl

from heldtospec.profile.models import TemporalStats


def analyze_temporal(series: pl.Series) -> TemporalStats:
    clean = series.drop_nulls()

    if clean.len() == 0:
        return TemporalStats(min="", max="", range_days=0.0)

    min_val = clean.min()
    max_val = clean.max()

    range_days = 0.0
    min_datetime = _as_datetime(min_val)
    max_datetime = _as_datetime(max_val)
    if min_datetime is not None and max_datetime is not None:
        range_days = (max_datetime - min_datetime).total_seconds() / 86400.0

    return TemporalStats(min=str(min_val), max=str(max_val), range_days=range_days)


def _as_datetime(value: object) -> datetime | None:
    """Normalize the two scalar types Polars returns for temporal columns."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, time.min)
    return None
