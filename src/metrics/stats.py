import polars as pl

from quivra.metric_result import MetricResult
from quivra.registry import register


@register
class ZeroVarianceCheck:
    """Checks if a column has zero variance (i.e., all values are the same).
    Returns 1.0 if variance is zero (only 1 unique value), 0.0 otherwise.
    Ignores nulls.
    """

    name = "zero_variance_check"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)

        col_name = col_names[0]

        # Calculate n_unique ignoring nulls
        # n_unique() in Polars includes nulls, so we drop them first
        n_unique = df.select(pl.col(col_name).drop_nulls().n_unique()).collect().item()

        # If n_unique is 1, variance is 0.
        # If n_unique is 0 (empty or all nulls), it's also "no variation", but strictly speaking not "one value".
        # However, for a "zero variance check", usually we care about columns that don't provide information.
        # Empty/all-null columns also don't provide information.
        # But let's stick to "only one value" as per description.

        is_zero_var = 1.0 if n_unique == 1 else 0.0
        return MetricResult(value=is_zero_var)
