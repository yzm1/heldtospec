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

@register
class OutlierCount:
    """Counts the number of outliers in a column.
    Parameters:
        method: "iqr" or "zscore" (default: "iqr")
        threshold:
            - For IQR: multiplier (default 1.5)
            - For Z-score: std dev count (default 3.0)
    Returns the count of outliers (integer).
    """

    name = "outlier_count"

    def __init__(self, method: str = "iqr", threshold: float = None):
        self.method = method.lower()
        if self.method not in ["iqr", "zscore"]:
            raise ValueError("Method must be 'iqr' or 'zscore'")

        if threshold is None:
            self.threshold = 1.5 if self.method == "iqr" else 3.0
        else:
            self.threshold = threshold

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0)
        col_name = col_names[0]

        if self.method == "iqr":
            # IQR method
            stats = df.select(
                [
                    pl.col(col_name).quantile(0.25).alias("q1"),
                    pl.col(col_name).quantile(0.75).alias("q3"),
                ]
            ).collect()

            q1 = stats["q1"][0]
            q3 = stats["q3"][0]

            if q1 is None or q3 is None:
                return MetricResult(value=0)

            iqr = q3 - q1
            lower_bound = q1 - (self.threshold * iqr)
            upper_bound = q3 + (self.threshold * iqr)

            outliers = (
                df.filter(
                    (pl.col(col_name) < lower_bound) | (pl.col(col_name) > upper_bound)
                )
                .select(pl.len())
                .collect()
                .item()
            )

            return MetricResult(value=outliers)

        else:
            # Z-score method
            stats = df.select(
                [
                    pl.col(col_name).mean().alias("mean"),
                    pl.col(col_name).std().alias("std"),
                ]
            ).collect()

            mean = stats["mean"][0]
            std = stats["std"][0]

            if mean is None or std is None or std == 0:
                return MetricResult(value=0)

            upper_bound = mean + (self.threshold * std)
            lower_bound = mean - (self.threshold * std)

            outliers = (
                df.filter(
                    (pl.col(col_name) < lower_bound) | (pl.col(col_name) > upper_bound)
                )
                .select(pl.len())
                .collect()
                .item()
            )

            return MetricResult(value=outliers)
