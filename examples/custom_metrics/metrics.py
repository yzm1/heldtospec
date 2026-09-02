from __future__ import annotations

import polars as pl

from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register
def always_pass(_: pl.LazyFrame) -> float:
    return 1.0


# TRLValueRangeCheck
@register
class TRLValueRangeCheck:
    """Checks % of numeric TRL scores within the valid range [1, 9] (inclusive)."""

    name = "trl_value_range_check_1_9"
    min_val = 1.0
    max_val = 9.0

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=100.0)
        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric/missing column '{col_name}'."
                )
                return MetricResult(value=None)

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
                return MetricResult(value=100.0)

            return MetricResult(value=(in_range_count / non_null_count) * 100.0)
        except Exception as e:
            logger.error(f"Error in {self.name} for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))


# AdoptionCategoryCheck
@register
class AdoptionCategoryCheck:
    """Checks the percentage of values in a column that are valid adoption categories."""

    name = "AdoptionCategoryCheck"

    # Class variable for valid categories
    valid_categories = {
        "Innovators",
        "Early Adopters",
        "Early Majority",
        "Laggards",
    }

    def __call__(self, column_lf: pl.LazyFrame) -> MetricResult:
        schema = column_lf.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=100.0)

        col_name = col_names[0]
        try:
            if col_name not in schema or schema[col_name] != pl.String:
                logger.warning(
                    f"Metric '{self.name}' applied to non-String or missing column '{col_name}'. Type was: {schema.get(col_name)}. Returning None."
                )
                return MetricResult(value=None)

            df = column_lf.collect()
            series = df.get_column(col_name)
            non_null_series = series.drop_nulls()
            non_null_count = len(non_null_series)

            if non_null_count == 0:
                return MetricResult(value=100.0)

            valid_count = non_null_series.is_in(list(self.valid_categories)).sum()

            return MetricResult(value=(valid_count / non_null_count) * 100.0)
        except Exception as e:
            logger.error(
                f"Error in {self.name} for column '{col_name}': {e}", exc_info=True
            )
            return MetricResult(value=None, error=str(e))
