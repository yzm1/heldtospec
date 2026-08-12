from typing import Any

import polars as pl

from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


@register(
    description="Check percentage of values in an allowed set",
    parameters={
        "allowed": {
            "type": list,
            "required": True,
            "description": "Allowed values (list)",
        }
    },
)
def enum_check(df_slice: pl.LazyFrame, allowed: list) -> MetricResult:
    """Calculate percentage of non-null values contained in allowed."""

    schema = df_slice.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None)

    col_name = col_names[0]
    data = df_slice.select(col_name).collect()
    values = data[col_name].to_list()

    non_null_values = [v for v in values if v is not None]
    if not non_null_values:
        return MetricResult(value=100.0)

    allowed_set = {str(v) for v in allowed}
    matches = sum(1 for v in non_null_values if str(v) in allowed_set)

    return MetricResult(value=(matches / len(non_null_values)) * 100.0)


@register
class AllowedValues:
    """Checks if values in a column are present in a whitelist of allowed values.

    Returns the count of values that are NOT in the allowed list.
    """

    name = "allowed_values"

    def __call__(self, df: pl.LazyFrame, values: list[Any]) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        try:
            # Filter for values NOT in the allowed list
            # is_in returns boolean, ~ negates it
            invalid_count = (
                df.filter(~pl.col(col_name).is_in(values))
                .select(pl.len())
                .collect()
                .item()
            )
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


@register
class ForbiddenValues:
    """Checks if values in a column are present in a blacklist of forbidden values.

    Returns the count of values that ARE in the forbidden list.
    """

    name = "forbidden_values"

    def __call__(self, df: pl.LazyFrame, values: list[Any]) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        try:
            # Filter for values IN the forbidden list
            invalid_count = (
                df.filter(pl.col(col_name).is_in(values))
                .select(pl.len())
                .collect()
                .item()
            )
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))
