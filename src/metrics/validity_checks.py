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
        if not df.columns:
            return 100.0  # Empty schema -> 100% valid
        col_name = df.columns[0]
        try:
            schema = df.collect_schema()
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

            # If no non-null values exist, 100% are valid (no invalid values found)
            if non_null_count == 0:
                return 100.0

            return (in_range_count / non_null_count) * 100.0
        except Exception as e:
            logger.error(f"Error in {self.name} for column '{col_name}': {e}")
            return None


# AdoptionCategoryCheck
@register
class AdoptionCategoryCheck:
    """Checks % of values matching allowed adoption categories ['Innovators', ...]."""

    name = "adoption_category_check"
    allowed_values = [
        "Innovators",
        "Early Adopters",
        "Early Majority",
        "Late Majority",
        "Laggards",
    ]

    def __call__(self, df: pl.LazyFrame) -> Optional[float]:
        if not df.columns:
            return 100.0  # Empty schema -> 100% valid
        col_name = df.columns[0]
        try:
            schema = df.collect_schema()
            if col_name not in schema or schema[col_name] not in [
                pl.String,
                pl.Categorical,
            ]:
                logger.warning(
                    f"Metric '{self.name}' applied to non-string/categorical or missing column '{col_name}'."
                )
                return None

            stats = df.select(
                [
                    pl.col(col_name).is_not_null().sum().alias("non_null_count"),
                    pl.col(col_name)
                    .filter(
                        pl.col(col_name).is_not_null()
                        & pl.col(col_name).is_in(self.allowed_values)
                    )
                    .count()
                    .alias("in_list_count"),
                ]
            ).collect()

            non_null_count = stats.item(0, "non_null_count")
            in_list_count = stats.item(0, "in_list_count")

            # If no non-null values, 100% are valid
            if non_null_count == 0:
                return 100.0
            return (in_list_count / non_null_count) * 100.0
        except Exception as e:
            logger.error(f"Error in {self.name} for column '{col_name}': {e}")
            return None
