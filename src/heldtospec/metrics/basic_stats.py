# --- src/metrics/basic_stats.py ---

from typing import Any

import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


def _non_numeric(dtype: pl.DataType | None) -> bool:
    """True when a column's dtype is one the numeric metrics decline.

    Their `__call__` has always checked `schema[col].is_numeric()` and returned
    None with a warning. Their `expression` could not check anything, because
    it was handed a column name and nothing else - so the batched path, which
    is the default, answered where the direct path refused::

        column_max on a string column   batched -> 'gamma'   direct -> None
        column_mean on a date column    batched -> datetime(2024, 1, 1, 12, 0)
        column_sum on a boolean column  batched -> 2

    The evaluator now passes the dtype alongside the column name. Returning
    None from `expression` makes the evaluator skip batching for that metric
    and fall through to `__call__`, which produces the refusal and the warning
    exactly as it always did.
    """
    return dtype is not None and not dtype.is_numeric()


@register
class DataExistsInSlice:
    """Checks if a DataFrame slice contains any data rows. Returns 1 if rows > 0, else 0."""

    name = "data_exists_in_slice"
    input_mode = MetricInputMode.SLICE

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        # Check if the schema itself is empty or if collecting 1 row yields nothing
        # FIXED: Use collect_schema()
        if not df.collect_schema().names():
            return MetricResult(value=0)
        val = 0 if df.limit(1).collect().is_empty() else 1
        return MetricResult(value=val)


@register
class RowCount:
    """Counts the total number of rows in the DataFrame slice."""

    name = "row_count"
    input_mode = MetricInputMode.SLICE

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        # Optimization: Use select(pl.len()) to count rows without materializing full dataframe
        count = df.select(pl.len()).collect().item()
        return MetricResult(value=count)

    def expression(self, col: str | None = None, **params: Any) -> pl.Expr:
        return pl.len().cast(pl.Int64)


@register
class ColumnNullPercentage:
    """Calculates the percentage of null values in the input column."""

    name = "column_null_percentage"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        # FIXED: Use collect_schema()
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)
        col_name = col_names[0]
        try:
            # We assume it's operating on a single column projection
            # But the expression one takes 'col' argument
            null_count = df.select(pl.col(col_name).null_count()).collect().item()
            total_count = df.select(pl.len()).collect().item()
            if total_count == 0:
                return MetricResult(value=0.0)
            return MetricResult(value=(null_count / total_count) * 100.0)
        except Exception as e:
            return MetricResult(value=None, error=str(e))

    def expression(self, col: str | None = None, **params: Any) -> pl.Expr:
        if not col:
            # Fallback or error? Usually evaluator provides col.
            # If default logic, maybe literal None?
            return pl.lit(0.0)

        # (null_count / len) * 100.0
        # Handle len=0 case? Polars handles 0/0 as NaN usually.
        # We can use fill_nan(0.0) or custom logic if needed.
        # But let's stick to simple expression
        return ((pl.col(col).null_count() / pl.len()) * 100.0).fill_nan(0.0)


@register
class ColumnUniquenessPercentage:
    """Calculates the percentage of unique values in the input column. (Unique Count / Total Non-Null Count)."""

    name = "column_uniqueness_percentage"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        # FIXED: Use collect_schema()
        col_names = df.collect_schema().names()
        if not col_names:
            return MetricResult(value=None)
        col_name = col_names[0]
        try:
            collected_col = df.select(pl.col(col_name)).collect().to_series()
            non_null_count = collected_col.drop_nulls().len()
            if non_null_count == 0:
                # A percentage over no values is undefined. Reporting 100%
                # would let a `min: 100` quality gate pass on no evidence.
                return MetricResult(value=None)

            unique_count = collected_col.n_unique()
            # Adjust unique count if null was present (n_unique includes null as one unique value)
            if collected_col.null_count() > 0:
                # Only decrement if there were actual non-null values to begin with
                if non_null_count > 0:
                    unique_count = max(0, unique_count - 1)

            return MetricResult(value=(unique_count / non_null_count) * 100.0)
        except Exception as e:
            logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))

    def expression(self, col: str | None = None, **params: Any) -> pl.Expr:
        if not col:
            # Fallback for uniqueness when no col provided? Usually invalid.
            return pl.lit(None)

        # Logic:
        # count() returns count of non-null values.
        # drop_nulls().n_unique() returns count of unique non-null values.
        # If count() == 0, return null (consistent with __call__).

        count_non_null = pl.col(col).count()
        n_unique_non_null = pl.col(col).drop_nulls().n_unique()

        return (
            pl.when(count_non_null == 0)
            .then(pl.lit(None, dtype=pl.Float64))
            .otherwise(
                (n_unique_non_null.cast(pl.Float64) / count_non_null.cast(pl.Float64))
                * 100.0
            )
        )


@register
class ColumnMean:
    """Calculates the mean of a numeric column, ignoring nulls."""

    name = "column_mean"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        # FIXED: Use collect_schema()
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None)
        col_name = col_names[0]
        try:
            # Use collect_schema() to avoid performance warning
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return MetricResult(value=None)
            mean_series = df.select(pl.col(col_name).mean()).collect().to_series()
            val = (
                float(mean_series[0])
                if not mean_series.is_empty() and mean_series[0] is not None
                else None
            )
            return MetricResult(value=val)
        except Exception as e:
            logger.error(f"Error calculating mean for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))

    def expression(
        self,
        col: str | None = None,
        dtype: pl.DataType | None = None,
        **params: Any,
    ) -> pl.Expr | None:
        if not col or _non_numeric(dtype):
            return None if col else pl.lit(None)
        return pl.col(col).mean()


@register
class ColumnStddev:
    """Calculates the standard deviation of a numeric column, ignoring nulls."""

    name = "column_stddev"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None)
        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return MetricResult(value=None)
            stddev_series = df.select(pl.col(col_name).std()).collect().to_series()
            val = (
                float(stddev_series[0])
                if not stddev_series.is_empty() and stddev_series[0] is not None
                else None
            )
            return MetricResult(value=val)
        except Exception as e:
            logger.error(
                f"Error calculating standard deviation for column '{col_name}': {e}"
            )
            return MetricResult(value=None, error=str(e))

    def expression(
        self,
        col: str | None = None,
        dtype: pl.DataType | None = None,
        **params: Any,
    ) -> pl.Expr | None:
        if not col or _non_numeric(dtype):
            return None if col else pl.lit(None)
        return pl.col(col).std()


@register
class ColumnMin:
    """Calculates the minimum value of a numeric column, ignoring nulls."""

    name = "column_min"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None)
        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return MetricResult(value=None)
            min_series = df.select(pl.col(col_name).min()).collect().to_series()
            val = (
                float(min_series[0])
                if not min_series.is_empty() and min_series[0] is not None
                else None
            )
            return MetricResult(value=val)
        except Exception as e:
            logger.error(f"Error calculating minimum for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))

    def expression(
        self,
        col: str | None = None,
        dtype: pl.DataType | None = None,
        **params: Any,
    ) -> pl.Expr | None:
        if not col or _non_numeric(dtype):
            return None if col else pl.lit(None)
        return pl.col(col).min()


@register
class ColumnMax:
    """Calculates the maximum value of a numeric column, ignoring nulls."""

    name = "column_max"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None)
        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return MetricResult(value=None)
            max_series = df.select(pl.col(col_name).max()).collect().to_series()
            val = (
                float(max_series[0])
                if not max_series.is_empty() and max_series[0] is not None
                else None
            )
            return MetricResult(value=val)
        except Exception as e:
            logger.error(f"Error calculating maximum for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))

    def expression(
        self,
        col: str | None = None,
        dtype: pl.DataType | None = None,
        **params: Any,
    ) -> pl.Expr | None:
        if not col or _non_numeric(dtype):
            return None if col else pl.lit(None)
        return pl.col(col).max()


@register
class ColumnMedian:
    """Calculates the median value of a numeric column, ignoring nulls."""

    name = "column_median"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None)
        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return MetricResult(value=None)
            median_series = df.select(pl.col(col_name).median()).collect().to_series()
            val = (
                float(median_series[0])
                if not median_series.is_empty() and median_series[0] is not None
                else None
            )
            return MetricResult(value=val)
        except Exception as e:
            logger.error(f"Error calculating median for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))

    def expression(
        self,
        col: str | None = None,
        dtype: pl.DataType | None = None,
        **params: Any,
    ) -> pl.Expr | None:
        if not col or _non_numeric(dtype):
            return None if col else pl.lit(None)
        return pl.col(col).median()


@register(
    description="Compute the pth percentile (0-100) of a numeric column",
    parameters={
        "p": {
            "type": int,
            "required": True,
            "description": "Percentile to compute (integer in [0, 100])",
        }
    },
)
class ColumnPercentile:
    """Compute the pth percentile of a numeric column."""

    name = "column_percentile"

    def __call__(self, df: pl.LazyFrame, p: int) -> MetricResult:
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
            return MetricResult(value=None)

        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric 'column_percentile' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return MetricResult(value=None)

            q = p / 100.0
            series = (
                df.select(pl.col(col_name).quantile(q, interpolation="linear"))
                .collect()
                .to_series()
            )

            if series.is_empty() or series[0] is None:
                return MetricResult(value=None)
            return MetricResult(value=float(series[0]))
        except Exception as e:
            logger.error(f"Error calculating percentile for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))

    def expression(
        self,
        col: str | None = None,
        *,
        p: int | None = None,
        dtype: pl.DataType | None = None,
        **kwargs: Any,
    ) -> pl.Expr | None:
        # `p` is declared required and `__call__` requires it, but this
        # defaulted it to 50 - so a config that named the metric and
        # forgot the percentile got the median, silently, with no
        # error and nothing in the result saying which percentile it
        # was. Returning None declines the batch and lets `__call__`
        # raise the missing-argument error the user needs to see.
        if not col:
            return pl.lit(None)
        if p is None or _non_numeric(dtype):
            return None
        q = p / 100.0
        return pl.col(col).quantile(q, interpolation="linear")


@register(
    category="basic_stats",
    description="Compute string length statistics (min/max/avg) for a text column",
)
class ColumnLengthStats:
    """Compute string length statistics for text columns.

    Calculates minimum, maximum, and average string length for text values in a column.
    Returns None for non-string columns or empty data.
    """

    name = "column_length_stats"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        """Calculate string length statistics for the first column in the DataFrame.

        Args:
            df: LazyFrame containing a single column.

        Returns:
            MetricResult with:
                - value: Average string length (float)
                - details: Dict with 'min', 'max', 'avg', and 'count' (non-null values)
                - error: Error message if calculation fails
        """
        schema = df.collect_schema()
        col_names = schema.names()

        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        try:
            # Check if column is string type
            col_type = schema[col_name]
            # Accept String, Utf8, and Null (all-null string column)
            if col_type not in (pl.String, pl.Utf8, pl.Null):
                logger.warning(
                    f"Metric 'column_length_stats' applied to non-string column '{col_name}' (type: {col_type}). Returning None."
                )
                return MetricResult(
                    value=None,
                    error=f"Column '{col_name}' is not a string type (got {col_type})",
                )

            # If column is Null type (all nulls), return early
            if col_type == pl.Null:
                return MetricResult(
                    value=None,
                    details={"min": None, "max": None, "avg": None, "count": 0},
                )

            # Compute length statistics using Polars expressions
            stats = (
                df.select(
                    [pl.col(col_name).str.len_chars().drop_nulls().alias("lengths")]
                )
                .select(
                    [
                        pl.col("lengths").min().alias("min_length"),
                        pl.col("lengths").max().alias("max_length"),
                        pl.col("lengths").mean().alias("avg_length"),
                        pl.col("lengths").count().alias("count"),
                    ]
                )
                .collect()
            )

            if stats.is_empty():
                return MetricResult(
                    value=None,
                    details={"min": None, "max": None, "avg": None, "count": 0},
                )

            row = stats.row(0, named=True)
            min_len = row["min_length"]
            max_len = row["max_length"]
            avg_len = row["avg_length"]
            count = row["count"]

            # Handle case where all values are null
            if count == 0:
                return MetricResult(
                    value=None,
                    details={"min": None, "max": None, "avg": None, "count": 0},
                )

            return MetricResult(
                value=float(avg_len) if avg_len is not None else None,
                details={
                    "min": int(min_len) if min_len is not None else None,
                    "max": int(max_len) if max_len is not None else None,
                    "avg": float(avg_len) if avg_len is not None else None,
                    "count": int(count),
                },
            )

        except Exception as e:
            logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))


@register
class ColumnSum:
    """Calculates the sum of a numeric column, ignoring nulls."""

    name = "column_sum"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None)
        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric or missing column '{col_name}'. Returning None."
                )
                return MetricResult(value=None)
            sum_series = df.select(pl.col(col_name).sum()).collect().to_series()
            val = (
                float(sum_series[0])
                if not sum_series.is_empty() and sum_series[0] is not None
                else None
            )
            return MetricResult(value=val)
        except Exception as e:
            logger.error(f"Error calculating sum for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))

    def expression(
        self,
        col: str | None = None,
        dtype: pl.DataType | None = None,
        **params: Any,
    ) -> pl.Expr | None:
        if not col or _non_numeric(dtype):
            return None if col else pl.lit(None)
        return pl.col(col).sum()


@register
class ColumnMinLength:
    """Calculates the minimum string length of a text column, ignoring nulls."""

    name = "column_min_length"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None)
        col_name = col_names[0]
        col_type = schema.get(col_name)
        if col_type not in (pl.String, pl.Utf8, pl.Null):
            return MetricResult(value=None, error=f"Column {col_name} is not string")

        try:
            # `len_chars`, not `len_bytes`. These numbers get read next to
            # `string_length_range`, which counts characters, and `heldtospec infer`
            # writes that rule from character counts too. Counting bytes here
            # made heldtospec contradict itself on any non-ASCII column: for
            # ["naïve", "café"] it reported lengths of 5 to 6 while
            # `string_length_range(min_length=4, max_length=5)` simultaneously
            # certified that no value was outside 4 to 5.
            min_len = df.select(pl.col(col_name).str.len_chars().min()).collect().item()

            return MetricResult(value=float(min_len) if min_len is not None else None)
        except Exception as e:
            logger.error(f"Error calculating min length for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))


@register
class ColumnMaxLength:
    """Calculates the maximum string length of a text column, ignoring nulls."""

    name = "column_max_length"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None)
        col_name = col_names[0]
        col_type = schema.get(col_name)
        if col_type not in (pl.String, pl.Utf8, pl.Null):
            return MetricResult(value=None, error=f"Column {col_name} is not string")

        try:
            max_len = df.select(pl.col(col_name).str.len_chars().max()).collect().item()

            return MetricResult(value=float(max_len) if max_len is not None else None)
        except Exception as e:
            logger.error(f"Error calculating max length for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))
