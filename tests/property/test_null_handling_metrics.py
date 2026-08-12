"""Property-based tests for null-handling metrics."""

import polars as pl
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from quivra.metrics.basic_stats import (
    ColumnMax,
    ColumnMean,
    ColumnMedian,
    ColumnMin,
    ColumnNullPercentage,
    ColumnStddev,
    ColumnSum,
    ColumnUniquenessPercentage,
)
from tests.conftest import st_float_values

NUMERIC_NULL_SAFE_METRICS = [
    ColumnNullPercentage(),
    ColumnUniquenessPercentage(),
    ColumnMean(),
    ColumnStddev(),
    ColumnMin(),
    ColumnMax(),
    ColumnMedian(),
    ColumnSum(),
]


@given(values=st.lists(st_float_values, min_size=0, max_size=200))
@settings(
    max_examples=50,
    suppress_health_check=[
        HealthCheck.function_scoped_fixture,
        HealthCheck.too_slow,
    ],
)
def test_numeric_metrics_handle_nulls(values):
    """Metrics should not error when nulls are present."""
    df = pl.DataFrame({"col": values}, schema={"col": pl.Float64}).lazy()

    for metric in NUMERIC_NULL_SAFE_METRICS:
        result = metric(df)
        assert result.error is None
