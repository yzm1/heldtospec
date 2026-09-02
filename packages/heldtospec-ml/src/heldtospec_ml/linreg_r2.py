from __future__ import annotations

import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register(input_mode=MetricInputMode.PREDICTOR_TARGET)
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
                error="scikit-learn not installed. Install or reinstall heldtospec-ml.",
            )

        try:
            # Materialises the full dataset for sklearn. A very large frame
            # will not fit; sampling or SGDRegressor would be the fix, and
            # neither is in scope here.
            df_X = X.collect() if isinstance(X, pl.LazyFrame) else X

            if df_X.height != len(y):
                return MetricResult(
                    value=None,
                    error=f"Shape mismatch: X={df_X.height}, y={len(y)}",
                )

            # Drop rows with a null in any predictor or in the target, and drop
            # them *together* so the two stay row-aligned. Without this, nulls
            # reached sklearn as NaN and the metric's error was a 500-character
            # sklearn message recommending imputer pipelines - which says
            # nothing about which column was at fault. `pearson_r` in this same
            # package already dropped nulls; this sibling did not.
            target = "__heldtospec_ml_target__"
            while target in df_X.columns:  # pragma: no cover - defensive
                target += "_"
            paired = df_X.with_columns(y.rename(target)).drop_nulls()

            if paired.height < 2:
                return MetricResult(
                    value=None,
                    error=(
                        "Insufficient data for regression (< 2 samples with no "
                        f"nulls; {df_X.height} row(s) before dropping nulls)"
                    ),
                )

            X_numpy = paired.drop(target).to_numpy()
            y_numpy = paired.get_column(target).to_numpy()

            reg = LinearRegression()
            reg.fit(X_numpy, y_numpy)
            score = reg.score(X_numpy, y_numpy)

            return MetricResult(value=score)
        except Exception as e:
            return MetricResult(value=None, error=str(e))
