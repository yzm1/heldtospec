from typing import Any, Protocol, runtime_checkable

import polars as pl


@runtime_checkable
class BatchableMetric(Protocol):
    """Protocol for metrics that can be executed as a batched Polars expression."""

    def expression(self, col: str | None = None, **params: Any) -> pl.Expr:
        """
        Returns a Polars expression to compute the metric.

        Args:
            col: The column name to apply the metric to.
                 For table-level metrics (like row_count), this may be None or ignored.
            **params: Parameters passed to the metric (e.g. min, max).

        Returns:
            A Polars Expression that evaluates to the metric result.
        """
        ...
