from datetime import date, datetime
from typing import Union

import polars as pl

from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


@register
class FutureDateCheck:
    """Checks if dates are in the future relative to a reference date (default: now).

    Returns the count of values that are strictly greater than the reference date.
    """

    name = "future_date_check"

    def __call__(
        self,
        df: pl.LazyFrame,
        reference_date: str | datetime | date | None = None,
    ) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]
        col_type = schema[col_name]

        try:
            if reference_date is None:
                ref_val = datetime.now()
                # If column is Date, use date()
                if col_type == pl.Date:
                    ref_val = ref_val.date()
            else:
                ref_val = reference_date
                # If string provided, let Polars handle comparison or parse it?
                # Polars can compare Date/Datetime with python objects usually.

            # Filter for values > ref_val
            invalid_count = (
                df.filter(pl.col(col_name) > ref_val).select(pl.len()).collect().item()
            )
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))
