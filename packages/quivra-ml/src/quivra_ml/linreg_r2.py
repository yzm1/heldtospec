from __future__ import annotations

import polars as pl

from quivra.metric_result import MetricResult
from quivra.registry import register


@register
class LinRegR2:
    name = "linreg_r2"

    def __call__(self, X: pl.LazyFrame, y: pl.Series) -> MetricResult:
        """Compute R2 score of Linear Regression (OLS) for given predictors (X) and target (y).

        Uses sklearn.linear_model.LinearRegression.
        Returns the R^2 score.
        """
        try:
            from sklearn.linear_model import LinearRegression
        except ImportError:
            return MetricResult(
                value=None,
                error="scikit-learn not installed. Please install quivra-ml[sklearn]",
            )

        try:
            # Collect data to memory for sklearn
            # Warning: Materializes full dataset. 1B rows will crash.
            # Ideally we should sample or use incremental learning (SGDRegressor)
            # but for now we follow the simple contract.

            # X is a LazyFrame, we need to collect it.
            # y is a Series (already materialized? Or lazy?)
            # The evaluator passes materialized Series for 'y' usually?
            # In quivra.evaluator, y is typically passed as pl.Series if coming from a tuple.

            if isinstance(X, pl.LazyFrame):
                df_X = X.collect()
            else:
                df_X = X

            # If y is lazy, collect it (unlikely for Series but possible in some arch)
            y_data = y

            # Prepare X and y
            # Sklearn expects (n_samples, n_features)
            X_numpy = df_X.to_numpy()
            y_numpy = y_data.to_numpy()

            # Check dimensions
            if X_numpy.shape[0] != y_numpy.shape[0]:
                return MetricResult(
                    value=None,
                    error=f"Shape mismatch: X={X_numpy.shape[0]}, y={y_numpy.shape[0]}",
                )

            if X_numpy.shape[0] < 2:
                return MetricResult(
                    value=None, error="Insufficient data for regression (< 2 samples)"
                )

            reg = LinearRegression()
            reg.fit(X_numpy, y_numpy)
            score = reg.score(X_numpy, y_numpy)

            return MetricResult(value=score)
        except Exception as e:
            return MetricResult(value=None, error=str(e))
