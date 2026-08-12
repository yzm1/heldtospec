import numpy as np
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
                df.filter((pl.col(col_name) - mean).abs() > limit)
                .select(pl.len())
                .collect()
                .item()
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


@register(
    description="Calculate Shannon entropy of a column's value distribution",
    parameters={
        "normalize": {
            "type": bool,
            "required": False,
            "default": False,
            "description": "If True, normalize to [0,1] by dividing by log(n_unique)",
        },
    },
)
def column_entropy(
    df: pl.LazyFrame,
    normalize: bool = False,
) -> MetricResult:
    """Calculate Shannon entropy of a column's value distribution.

    Higher entropy indicates more uniform distribution (more information).
    Lower entropy indicates more concentrated values (less diversity).

    Args:
        df: LazyFrame with one column.
        normalize: If True, normalize entropy to [0, 1] range.

    Returns:
        Entropy value (in nats if normalize=False, [0,1] if normalize=True).
    """
    import math

    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns")

    col_name = col_names[0]

    try:
        # Count value occurrences
        counts = (
            df.select(pl.col(col_name).drop_nulls())
            .group_by(col_name)
            .agg(pl.len().alias("count"))
            .collect()
        )

        if counts.is_empty():
            return MetricResult(value=0.0, details={"n_unique": 0})

        total = counts["count"].sum()
        if total == 0:
            return MetricResult(value=0.0, details={"n_unique": 0})

        # Calculate probabilities and entropy: -sum(p * log(p))
        probabilities = counts["count"] / total
        entropy = 0.0
        for p in probabilities:
            if p > 0:
                entropy -= p * math.log(p)

        n_unique = len(counts)

        if normalize and n_unique > 1:
            max_entropy = math.log(n_unique)
            entropy = entropy / max_entropy if max_entropy > 0 else 0.0

        return MetricResult(
            value=round(entropy, 6),
            details={"n_unique": n_unique, "total_count": total},
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Calculate skewness (asymmetry) of a numeric column's distribution",
)
def column_skewness(df: pl.LazyFrame) -> MetricResult:
    """Calculate skewness of a numeric column.

    Skewness measures the asymmetry of a distribution:
    - Positive skew: tail extends to the right (mean > median)
    - Negative skew: tail extends to the left (mean < median)
    - Zero skew: symmetric distribution

    Returns:
        Skewness value using Fisher's definition.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns")

    col_name = col_names[0]
    if not schema[col_name].is_numeric():
        return MetricResult(value=None, error=f"Column {col_name} is not numeric")

    try:
        # Polars has native skew() function
        skewness = df.select(pl.col(col_name).skew()).collect().item()

        if skewness is None:
            return MetricResult(
                value=None, error="Could not calculate skewness (insufficient data?)"
            )

        return MetricResult(value=round(skewness, 6))

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Calculate kurtosis (tail heaviness) of a numeric column's distribution",
    parameters={
        "excess": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, return excess kurtosis (Fisher's, normal=0). If False, return Pearson's kurtosis (normal=3).",
        },
    },
)
def column_kurtosis(df: pl.LazyFrame, excess: bool = True) -> MetricResult:
    """Calculate kurtosis of a numeric column.

    Kurtosis measures the 'tailedness' of a distribution:
    - Positive (excess) kurtosis: heavier tails than normal (leptokurtic)
    - Negative (excess) kurtosis: lighter tails than normal (platykurtic)
    - Zero excess kurtosis: similar to normal distribution

    Args:
        df: LazyFrame with one numeric column.
        excess: If True, return excess kurtosis (normal=0). Default True.

    Returns:
        Kurtosis value.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns")

    col_name = col_names[0]
    if not schema[col_name].is_numeric():
        return MetricResult(value=None, error=f"Column {col_name} is not numeric")

    try:
        # Polars has native kurtosis() function - returns excess kurtosis by default
        # fisher parameter: True = excess kurtosis (normal=0), False = Pearson's (normal=3)
        kurtosis = df.select(pl.col(col_name).kurtosis(fisher=excess)).collect().item()

        if kurtosis is None:
            return MetricResult(
                value=None, error="Could not calculate kurtosis (insufficient data?)"
            )

        return MetricResult(value=round(kurtosis, 6), details={"excess": excess})

    except Exception as e:
        return MetricResult(value=None, error=str(e))

