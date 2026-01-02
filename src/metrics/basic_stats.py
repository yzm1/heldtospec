# --- src/metrics/basic_stats.py ---
from typing import Optional

import polars as pl

from quivra.log import logger
from quivra.registry import register


@register
class DataExistsInSlice:
    """Checks if a DataFrame slice contains any data rows. Returns 1 if rows > 0, else 0."""

    name = "data_exists_in_slice"

    def __call__(self, df: pl.LazyFrame) -> int:
        # Check if the schema itself is empty or if collecting 1 row yields nothing
        # FIXED: Use collect_schema()
        if not df.collect_schema().names():
            return 0
        return 0 if df.limit(1).collect().is_empty() else 1


@register
class RowCount:
    """Counts the total number of rows in the DataFrame slice."""

    name = "row_count"

    def __call__(self, df: pl.LazyFrame) -> int:
        # For LazyFrame, collect() is needed to get the actual count.
        # For performance on huge data, consider approx_unique or sampling if exact count isn't needed.
        return df.collect().height


@register
class ColumnNullPercentage:
    """Calculates the percentage of null values in the input column."""

    name = "column_null_percentage"

    def __call__(self, df: pl.LazyFrame) -> float | None:
        # FIXED: Use collect_schema()
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return 0.0
        col_name = col_names[0]
        try:
            null_prop_series = (
                df.select(pl.col(col_name).is_null().mean()).collect().to_series()
            )
            if null_prop_series.is_empty() or null_prop_series[0] is None:
                # Check if the input frame was empty to decide return value
                return 0.0 if df.select(pl.count()).collect().item() == 0 else None
            return float(null_prop_series[0]) * 100.0
        except Exception as e:
            logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
            return None


@register
class ColumnUniquenessPercentage:
    """Calculates the percentage of unique values in the input column. (Unique Count / Total Non-Null Count)."""

    name = "column_uniqueness_percentage"

    def __call__(self, df: pl.LazyFrame) -> float | None:
        # FIXED: Use collect_schema()
        col_names = df.collect_schema().names()
        if not col_names:
            return 100.0  # Treat empty schema as 100% unique (no duplicates)
        col_name = col_names[0]
        try:
            collected_col = df.select(pl.col(col_name)).collect().to_series()
            non_null_count = collected_col.drop_nulls().len()
            if non_null_count == 0:
                # If no non-null values, consider it 100% unique (no non-unique non-nulls found)
                return 100.0

            unique_count = collected_col.n_unique()
            # Adjust unique count if null was present (n_unique includes null as one unique value)
            if collected_col.null_count() > 0:
                # Only decrement if there were actual non-null values to begin with
                if non_null_count > 0:
                    unique_count = max(0, unique_count - 1)

            return (unique_count / non_null_count) * 100.0
        except Exception as e:
            logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
            return None


@register
class ColumnMean:
    """Calculates the mean of a numeric column, ignoring nulls."""

    name = "column_mean"

    def __call__(self, df: pl.LazyFrame) -> float | None:
        # FIXED: Use collect_schema()
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return None
        col_name = col_names[0]
        try:
            # Use collect_schema() to avoid performance warning
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return None
            mean_series = df.select(pl.col(col_name).mean()).collect().to_series()
            return (
                float(mean_series[0])
                if not mean_series.is_empty() and mean_series[0] is not None
                else None
            )
        except Exception as e:
            logger.error(f"Error calculating mean for column '{col_name}': {e}")
            return None


@register
class ColumnStddev:
    """Calculates the standard deviation of a numeric column, ignoring nulls."""

    name = "column_stddev"

    def __call__(self, df: pl.LazyFrame) -> float | None:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return None
        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return None
            stddev_series = df.select(pl.col(col_name).std()).collect().to_series()
            return (
                float(stddev_series[0])
                if not stddev_series.is_empty() and stddev_series[0] is not None
                else None
            )
        except Exception as e:
            logger.error(
                f"Error calculating standard deviation for column '{col_name}': {e}"
            )
            return None


@register
class ColumnMin:
    """Calculates the minimum value of a numeric column, ignoring nulls."""

    name = "column_min"

    def __call__(self, df: pl.LazyFrame) -> float | None:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return None
        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return None
            min_series = df.select(pl.col(col_name).min()).collect().to_series()
            return (
                float(min_series[0])
                if not min_series.is_empty() and min_series[0] is not None
                else None
            )
        except Exception as e:
            logger.error(f"Error calculating minimum for column '{col_name}': {e}")
            return None


@register
class ColumnMax:
    """Calculates the maximum value of a numeric column, ignoring nulls."""

    name = "column_max"

    def __call__(self, df: pl.LazyFrame) -> float | None:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return None
        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return None
            max_series = df.select(pl.col(col_name).max()).collect().to_series()
            return (
                float(max_series[0])
                if not max_series.is_empty() and max_series[0] is not None
                else None
            )
        except Exception as e:
            logger.error(f"Error calculating maximum for column '{col_name}': {e}")
            return None


@register
class ColumnMedian:
    """Calculates the median value of a numeric column, ignoring nulls."""

    name = "column_median"

    def __call__(self, df: pl.LazyFrame) -> float | None:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return None
        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return None
            median_series = df.select(pl.col(col_name).median()).collect().to_series()
            return (
                float(median_series[0])
                if not median_series.is_empty() and median_series[0] is not None
                else None
            )
        except Exception as e:
            logger.error(f"Error calculating median for column '{col_name}': {e}")
            return None


@register(
    description="Compute the pth percentile (0-100) of a numeric column",
    param_schema={
        "p": {
            "type": int,
            "required": True,
            "description": "Percentile to compute (integer in [0, 100])",
        }
    },
)
def column_percentile(df: pl.LazyFrame, p: int) -> float | None:
    """Compute the pth percentile of a numeric column.

    Args:
        df: LazyFrame containing a single column.
        p: Percentile in [0, 100].

    Returns:
        Percentile value as float, or None when not computable.

    Raises:
        ValueError: if p is outside [0, 100].
    """

    if p < 0 or p > 100:
        raise ValueError(f"Percentile p must be in [0, 100], got {p}")

    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return None

    col_name = col_names[0]
    try:
        if col_name not in schema or not schema[col_name].is_numeric():
            logger.warning(
                f"Metric 'column_percentile' applied to non-numeric or missing column '{col_name}'. Returning None."
            )
            return None

        q = p / 100.0
        series = (
            df.select(pl.col(col_name).quantile(q, interpolation="linear"))
            .collect()
            .to_series()
        )

        if series.is_empty() or series[0] is None:
            return None
        return float(series[0])
    except Exception as e:
        logger.error(
            f"Error calculating percentile p={p} for column '{col_name}': {e}",
            exc_info=True,
        )
        return None
