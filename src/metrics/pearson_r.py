from __future__ import annotations

import polars as pl

from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


@register
class PearsonR:
    name = "pearson_r"

    def __call__(self, X: pl.LazyFrame, y: pl.Series) -> MetricResult:
        """Compute Pearson correlation between each predictor column in X and target y.

        Returns a MetricResult with details={predictor_col: r or None}.
        """

        try:
            X_df = X.collect()
        except Exception as exc:
            logger.error(f"{self.name}: failed to collect predictors: {exc}")
            return MetricResult(value=None, details={})

        if X_df.is_empty() or y.is_empty():
            return MetricResult(value=None, details={col: None for col in X_df.columns})

        y_float = y.cast(pl.Float64, strict=False)

        results: dict[str, float | None] = {}
        for col in X_df.columns:
            x_float = X_df[col].cast(pl.Float64, strict=False)
            pair_df = pl.DataFrame({"x": x_float, "y": y_float}).drop_nulls()
            if pair_df.height < 2:
                results[col] = None
                continue

            # Correlation is undefined if either series is constant.
            if pair_df["x"].n_unique() < 2 or pair_df["y"].n_unique() < 2:
                results[col] = None
                continue

            try:
                corr_val = pair_df.select(pl.corr("x", "y")).item()
            except Exception as exc:
                logger.warning(f"{self.name}: corr failed for '{col}': {exc}")
                results[col] = None
                continue

            results[col] = float(corr_val) if corr_val is not None else None

        return MetricResult(value=None, details=results)

        return results
