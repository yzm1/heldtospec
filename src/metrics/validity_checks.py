# metrics/validity_checks.py

from typing import Optional

import polars as pl

from quivra.log import logger  # Import logger
from quivra.registry import register


# TRLValueRangeCheck
@register
class TRLValueRangeCheck:
    """Checks % of numeric TRL scores within the valid range [1, 9] (inclusive)."""

    name = "trl_value_range_check_1_9"
    min_val = 1.0
    max_val = 9.0

    def __call__(self, df: pl.LazyFrame) -> Optional[float]:
        # FIXED: Use collect_schema()
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return 100.0
        col_name = col_names[0]
        try:
            # FIXED: Use schema collected above
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric/missing column '{col_name}'."
                )
                return None

            stats = df.select(
                [
                    pl.col(col_name).is_not_null().sum().alias("non_null_count"),
                    pl.col(col_name)
                    .filter(
                        pl.col(col_name).is_not_null()
                        & (pl.col(col_name) >= self.min_val)
                        & (pl.col(col_name) <= self.max_val)
                    )
                    .count()
                    .alias("in_range_count"),
                ]
            ).collect()

            non_null_count = stats.item(0, "non_null_count")
            in_range_count = stats.item(0, "in_range_count")

            if non_null_count == 0:
                return 100.0

            return (in_range_count / non_null_count) * 100.0
        except Exception as e:
            logger.error(f"Error in {self.name} for column '{col_name}': {e}")
            return None


# AdoptionCategoryCheck
@register
class AdoptionCategoryCheck:
    """Checks the percentage of values in a column that are valid adoption categories."""

    name = "AdoptionCategoryCheck"  # Added name attribute for clarity if needed

    valid_categories = {
        "Innovators",
        "Early Adopters",
        "Early Majority",
        "Laggards",
    }

    def __call__(
        self, column_lf: pl.LazyFrame
    ) -> Optional[float]:  # Changed arg name for clarity
        schema = column_lf.collect_schema()
        col_names = schema.names()
        if not col_names:
            return 100.0

        col_name = col_names[0]
        try:
            # FIXED: Use schema collected above
            if col_name not in schema or schema[col_name] != pl.String:
                logger.warning(
                    f"Metric '{self.name}' applied to non-String or missing column '{col_name}'. Type was: {schema.get(col_name)}. Returning None."
                )
                return None

            df = column_lf.collect()
            # total_count = len(df) # This includes nulls if they weren't filtered before metric
            # Consider only non-null values for the total in percentage calculation

            series = df.get_column(col_name)
            non_null_series = series.drop_nulls()
            non_null_count = len(non_null_series)

            if (
                non_null_count == 0
            ):  # If all values were null or the column was empty after drop_nulls
                return 100.0  # All (zero) non-null values are valid.

            valid_count = non_null_series.is_in(
                list(self.valid_categories)
            ).sum()  # is_in expects a list

            return (valid_count / non_null_count) * 100.0
        except Exception as e:
            logger.error(f"Error in {self.name} for column '{col_name}': {e}")
            return None  # Return None on other unexpected errors
