# --- src/metrics/completeness.py ---
"""Metrics for assessing data completeness and coverage."""

import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register
class DuplicateRowCount:
    """Counts the number of duplicate rows in the dataset.

    Returns the total number of rows that are duplicates (not including the first occurrence).
    For example, if a row appears 3 times, this counts 2 of them as duplicates.

    Returns 0 if all rows are unique.
    """

    name = "duplicate_row_count"
    input_mode = MetricInputMode.SLICE

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        try:
            # Optimization: Use select(pl.len()) to avoid materialization
            total_rows = df.select(pl.len()).collect().item()
            unique_rows = df.unique().select(pl.len()).collect().item()

            # Duplicate count = total - unique
            duplicate_count = total_rows - unique_rows

            return MetricResult(value=duplicate_count)
        except Exception as e:
            logger.error(f"Error calculating {self.name}: {e}")
            return MetricResult(value=None, error=str(e))


@register
class ColumnCardinality:
    """Counts distinct values in a column, counting NULL as one of them.

    The null clause belongs in this first line because the registry uses it
    as the metric's description, which is all a listing shows. Its neighbour
    `column_uniqueness_percentage` states its denominator there -- "(Unique
    Count / Total Non-Null Count)" -- and the two treat nulls oppositely, so
    a reader comparing them in `heldtospec plugins list` could not tell.

    This is useful for understanding the distribution and variety of values in a column.

    Returns 0 for empty columns.
    """

    name = "column_cardinality"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        # Get schema to find column name
        schema = df.collect_schema()
        col_names = schema.names()

        if not col_names:
            return MetricResult(value=0)

        col_name = col_names[0]

        try:
            # Use n_unique() which counts distinct values including null
            cardinality = df.select(pl.col(col_name)).collect().to_series().n_unique()
            return MetricResult(value=int(cardinality))
        except Exception as e:
            logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))
