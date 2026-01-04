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
        n_unique = df.select(pl.col(col_name).drop_nulls().n_unique()).collect().item()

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

    def __call__(
        self, df: pl.LazyFrame, method: str = "iqr", threshold: float = None
    ) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0)
        col_name = col_names[0]

        method = method.lower()
        if method not in ["iqr", "zscore"]:
            return MetricResult(value=0, error="Method must be 'iqr' or 'zscore'")

        if threshold is None:
            threshold = 1.5 if method == "iqr" else 3.0

        if method == "iqr":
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
            lower_bound = q1 - (threshold * iqr)
            upper_bound = q3 + (threshold * iqr)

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

            upper_bound = mean + (threshold * std)
            lower_bound = mean - (threshold * std)

            outliers = (
                df.filter(
                    (pl.col(col_name) < lower_bound) | (pl.col(col_name) > upper_bound)
                )
                .select(pl.len())
                .collect()
                .item()
            )

            return MetricResult(value=outliers)


@register
class PercentileBounds:
    """Checks if the Xth percentile of a column is within a specified range.
    Parameters:
        percentile: The percentile to compute (0.0 to 1.0).
        min_val: Minimum allowed value (inclusive). Optional.
        max_val: Maximum allowed value (inclusive). Optional.
    Returns:
        1.0 if within bounds, 0.0 otherwise.
    """

    name = "percentile_bounds"

    def __call__(
        self,
        df: pl.LazyFrame,
        percentile: float,
        min_val: float = None,
        max_val: float = None,
    ) -> MetricResult:
        if not (0.0 <= percentile <= 1.0):
            return MetricResult(
                value=0.0, error="Percentile must be between 0.0 and 1.0"
            )

        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0, error="No columns in DataFrame")

        col_name = col_names[0]

        # Calculate percentile
        val = df.select(pl.col(col_name).quantile(percentile)).collect().item()

        if val is None:
            return MetricResult(value=0.0, error="Percentile calculation returned None")

        # Check bounds
        if min_val is not None and val < min_val:
            return MetricResult(
                value=0.0,
                details={"message": f"Value {val} is less than min_val {min_val}"},
            )
        if max_val is not None and val > max_val:
            return MetricResult(
                value=0.0,
                details={"message": f"Value {val} is greater than max_val {max_val}"},
            )

        return MetricResult(value=1.0, details={"calculated_value": val})


@register
class CorrelationBounds:
    """Checks if the correlation between the primary column and a target column is within bounds.
    Parameters:
        target_col: The name of the column to correlate with.
        min_corr: Minimum allowed correlation (inclusive). Optional.
        max_corr: Maximum allowed correlation (inclusive). Optional.
        method: 'pearson' or 'spearman' (default: 'pearson').
    Returns:
        1.0 if within bounds, 0.0 otherwise.
    """

    name = "correlation_bounds"

    def __call__(
        self,
        df: pl.LazyFrame,
        target_col: str,
        min_corr: float = None,
        max_corr: float = None,
        method: str = "pearson",
    ) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()

        if not col_names:
            return MetricResult(value=0.0, error="No columns in DataFrame")

        if target_col not in col_names:
            return MetricResult(
                value=0.0,
                error=f"Target column '{target_col}' not found in DataFrame. Available: {col_names}",
            )

        primary_col = None
        for c in col_names:
            if c != target_col:
                primary_col = c
                break

        if primary_col is None:
            return MetricResult(
                value=0.0,
                error="Could not identify primary column (only target_col found?)",
            )

        method = method.lower()
        if method not in ["pearson", "spearman"]:
            return MetricResult(value=0.0, error="Method must be 'pearson' or 'spearman'")

        # Calculate correlation
        if method == "pearson":
            corr_val = df.select(pl.corr(primary_col, target_col)).collect().item()
        else:
            # Spearman: rank correlation
            corr_val = (
                df.select(
                    pl.corr(pl.col(primary_col).rank(), pl.col(target_col).rank())
                )
                .collect()
                .item()
            )

        if corr_val is None:
            return MetricResult(
                value=0.0, error="Correlation calculation returned None (not enough data?)"
            )

        # Check bounds
        if min_corr is not None and corr_val < min_corr:
            return MetricResult(
                value=0.0,
                details={
                    "message": f"Correlation {corr_val} is less than min_corr {min_corr}",
                    "correlation": corr_val,
                },
            )
        if max_corr is not None and corr_val > max_corr:
            return MetricResult(
                value=0.0,
                details={
                    "message": f"Correlation {corr_val} is greater than max_corr {max_corr}",
                    "correlation": corr_val,
                },
            )

        return MetricResult(value=1.0, details={"correlation": corr_val})
