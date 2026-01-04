from __future__ import annotations

import polars as pl

from quivra.metric_result import MetricResult
from quivra.registry import register


@register
class LinRegR2:
    name = "linreg_r2"

    def __call__(self, X: pl.LazyFrame, y: pl.Series) -> MetricResult:
        """Compute R2 score of Linear Regression.

        Placeholder implementation.
        """
        return MetricResult(value=None, error="Not implemented")
