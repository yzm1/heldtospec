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


@register(
    description="Count outliers using IQR or Z-score method",
    parameters={
        "method": {
            "type": str,
            "required": False,
            "default": "iqr",
            "description": "Method to use: 'iqr' or 'zscore'",
        },
        "threshold": {
            "type": float,
            "required": False,
            "default": 1.5,
            "description": "Threshold multiplier (e.g., 1.5 for IQR, 3.0 for Z-score)",
        },
    },
)
def outlier_count(
    df: pl.LazyFrame, method: str = "iqr", threshold: float = 1.5
) -> MetricResult:
    """Count outliers in a numeric column.

    Args:
        df: LazyFrame with one numeric column.
        method: 'iqr' (Interquartile Range) or 'zscore' (Standard Score).
        threshold: Multiplier for the method.
                   For IQR: outliers are < Q1 - threshold*IQR or > Q3 + threshold*IQR.
                   For Z-score: outliers are |z| > threshold.

    Returns:
        Count of outlier rows.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=0)

    col_name = col_names[0]
    if not schema[col_name].is_numeric():
        return MetricResult(value=None, error=f"Column {col_name} is not numeric")

    try:
        if method == "iqr":
            # Calculate Q1, Q3
            # Note: quantile in lazy frame is an aggregation.
            stats = df.select(
                [
                    pl.col(col_name).quantile(0.25).alias("q1"),
                    pl.col(col_name).quantile(0.75).alias("q3"),
                ]
            ).collect()

            q1 = stats.item(0, "q1")
            q3 = stats.item(0, "q3")

            if q1 is None or q3 is None:
                return MetricResult(value=0)  # Not enough data

            iqr = q3 - q1
            lower_bound = q1 - (threshold * iqr)
            upper_bound = q3 + (threshold * iqr)

            outlier_count = (
                df.filter(
                    (pl.col(col_name) < lower_bound) | (pl.col(col_name) > upper_bound)
                )
                .collect()
                .height
            )
            return MetricResult(
                value=outlier_count, details={"q1": q1, "q3": q3, "iqr": iqr}
            )

        elif method == "zscore":
            # Calculate mean and std
            stats = df.select(
                [
                    pl.col(col_name).mean().alias("mean"),
                    pl.col(col_name).std().alias("std"),
                ]
            ).collect()

            mean = stats.item(0, "mean")
            std = stats.item(0, "std")

            if mean is None or std is None or std == 0:
                return MetricResult(value=0)

            # |(x - mean) / std| > threshold
            # => |x - mean| > threshold * std

            limit = threshold * std
            outlier_count = (
                df.filter((pl.col(col_name) - mean).abs() > limit).collect().height
            )
            return MetricResult(value=outlier_count, details={"mean": mean, "std": std})

        else:
            return MetricResult(value=None, error=f"Unknown method: {method}")

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Check if a percentile value falls within a specified range",
    parameters={
        "percentile": {
            "type": float,
            "required": True,
            "description": "Percentile to check (0.0-1.0 or 0-100 depending on impl, let's use 0.0-1.0)",
        },
        "min_value": {
            "type": float,
            "required": False,
            "default": None,
            "description": "Minimum allowed value for the percentile",
        },
        "max_value": {
            "type": float,
            "required": False,
            "default": None,
            "description": "Maximum allowed value for the percentile",
        },
    },
)
def percentile_bounds(
    df: pl.LazyFrame,
    percentile: float,
    min_value: float | None = None,
    max_value: float | None = None,
) -> MetricResult:
    """Check if a percentile value is within bounds.

    Returns 1.0 if within bounds, 0.0 if outside.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns")

    col_name = col_names[0]
    if not schema[col_name].is_numeric():
        return MetricResult(value=None, error=f"Column {col_name} is not numeric")

    try:
        # Polars quantile takes 0.0-1.0
        if percentile > 1.0:
            # Assume user meant 95 -> 0.95? Or just error?
            # Let's be strict or normalize?
            # Standard is 0-1 usually for quantile functions.
            if percentile <= 100.0:
                percentile = percentile / 100.0
            else:
                return MetricResult(
                    value=None, error="Percentile must be between 0 and 100"
                )

        val = df.select(pl.col(col_name).quantile(percentile)).collect().item()

        if val is None:
            return MetricResult(
                value=None, error="Could not calculate percentile (empty data?)"
            )

        valid = True
        if min_value is not None and val < min_value:
            valid = False
        if max_value is not None and val > max_value:
            valid = False

        return MetricResult(value=1.0 if valid else 0.0, details={"actual_value": val})

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Check correlation between two columns",
    parameters={
        "min_correlation": {
            "type": float,
            "required": False,
            "default": None,
            "description": "Minimum allowed correlation (-1.0 to 1.0)",
        },
        "max_correlation": {
            "type": float,
            "required": False,
            "default": None,
            "description": "Maximum allowed correlation (-1.0 to 1.0)",
        },
        "method": {
            "type": str,
            "required": False,
            "default": "pearson",
            "description": "Correlation method (currently only 'pearson' supported)",
        },
    },
)
def correlation_bounds(
    df: pl.LazyFrame,
    min_correlation: float | None = None,
    max_correlation: float | None = None,
    method: str = "pearson",
) -> MetricResult:
    """Check correlation between two columns.

    Returns 1.0 if within bounds, 0.0 if outside.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if len(col_names) < 2:
        return MetricResult(value=None, error="Need 2 columns for correlation")

    col_a = col_names[0]
    col_b = col_names[1]

    if not (schema[col_a].is_numeric() and schema[col_b].is_numeric()):
        return MetricResult(value=None, error="Columns must be numeric")

    try:
        # Polars corr is pearson by default
        corr_val = df.select(pl.corr(col_a, col_b)).collect().item()

        if corr_val is None:
            # Can happen if variance is 0
            return MetricResult(
                value=None, error="Could not calculate correlation (zero variance?)"
            )

        valid = True
        if min_correlation is not None and corr_val < min_correlation:
            valid = False
        if max_correlation is not None and corr_val > max_correlation:
            valid = False

        return MetricResult(
            value=1.0 if valid else 0.0, details={"correlation": corr_val}
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))
