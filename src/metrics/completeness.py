# --- src/metrics/completeness.py ---
"""Metrics for assessing data completeness and coverage."""

import polars as pl

from quivra.log import logger
from quivra.registry import register


@register
class DuplicateRowCount:
    """Counts the number of duplicate rows in the dataset.

    Returns the total number of rows that are duplicates (not including the first occurrence).
    For example, if a row appears 3 times, this counts 2 of them as duplicates.

    Returns 0 if all rows are unique.
    """

    name = "duplicate_row_count"

    def __call__(self, df: pl.LazyFrame) -> int:
        try:
            # Get total row count
            total_rows = df.collect().height

            # Get unique row count
            unique_rows = df.unique().collect().height

            # Duplicate count = total - unique
            duplicate_count = total_rows - unique_rows

            return duplicate_count
        except Exception as e:
            logger.error(f"Error calculating {self.name}: {e}")
            return 0


@register
class ColumnCardinality:
    """Counts the number of unique (distinct) values in a column.

    This is useful for understanding the distribution and variety of values in a column.
    Includes NULL as a distinct value if present.

    Returns 0 for empty columns.
    """

    name = "column_cardinality"

    def __call__(self, df: pl.LazyFrame) -> int:
        # Get schema to find column name
        schema = df.collect_schema()
        col_names = schema.names()

        if not col_names:
            return 0

        col_name = col_names[0]

        try:
            # Use n_unique() which counts distinct values including null
            cardinality = df.select(pl.col(col_name)).collect().to_series().n_unique()
            return int(cardinality)
        except Exception as e:
            logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
            return 0
