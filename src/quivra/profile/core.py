from typing import List, Optional

import polars as pl

from quivra.profile.analyzers.boolean import analyze_boolean
from quivra.profile.analyzers.numeric import analyze_numeric
from quivra.profile.analyzers.string import analyze_string
from quivra.profile.analyzers.temporal import analyze_temporal
from quivra.profile.insights import generate_insights
from quivra.profile.models import ColumnProfile, TableProfile


def profile_table(
    df: pl.DataFrame, name: str = "dataset", minimal: bool = False
) -> TableProfile:
    row_count = df.height
    col_count = df.width
    size_bytes = df.estimated_size()

    columns = {}

    for col_name in df.columns:
        series = df[col_name]
        dtype = str(series.dtype)

        null_count = series.null_count()
        null_pct = (null_count / row_count * 100) if row_count > 0 else 0.0

        # Calculate distinct count for all types if not too expensive
        # For very large datasets this might be slow, but for profiling it's usually expected
        distinct_count = series.n_unique()

        profile = ColumnProfile(
            name=col_name,
            dtype=dtype,
            total_count=row_count,
            null_count=null_count,
            null_pct=null_pct,
            distinct_count=distinct_count,
            samples=series.head(5).to_list(),
        )

        if not minimal:
            if series.dtype.is_numeric():
                profile.numeric_stats = analyze_numeric(series)
            elif series.dtype == pl.String or series.dtype == pl.Categorical:
                profile.string_stats = analyze_string(series)
            elif series.dtype in (pl.Date, pl.Datetime, pl.Time):
                profile.temporal_stats = analyze_temporal(series)
            elif series.dtype == pl.Boolean:
                profile.boolean_stats = analyze_boolean(series)

        columns[col_name] = profile

    table_profile = TableProfile(
        name=name,
        row_count=row_count,
        column_count=col_count,
        size_bytes=size_bytes,
        columns=columns,
    )

    if not minimal:
        generate_insights(table_profile)

    return table_profile
