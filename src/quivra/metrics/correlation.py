"""Correlation metrics for the ``predictor_target_correlation`` scope.

Metrics in this module take the ``(predictors, target)`` pair that
``PredictorTargetCorrelationScope`` yields, rather than a single LazyFrame:

    metric_fn(X: pl.LazyFrame, y: pl.Series, **params) -> MetricResult

Before this module existed the scope had no metric that could consume its
output at all - ``pearson_r`` was referenced by the README and by
tests/fixtures/configs/valid_full_featured.yaml but was never implemented, so
the whole scope was unusable.
"""

import math

import polars as pl

from quivra.metric_result import MetricResult
from quivra.registry import MetricCategory, register


@register(
    description="Pearson correlation between each predictor column and the target",
    category=MetricCategory.CORRELATION,
    parameters={
        "min_abs_correlation": {
            "type": float,
            "required": False,
            "default": None,
            "description": (
                "If set, the metric fails when no predictor reaches this "
                "absolute correlation with the target."
            ),
        },
    },
)
def pearson_r(
    X: pl.LazyFrame,
    y: pl.Series,
    min_abs_correlation: float | None = None,
) -> MetricResult:
    """Pearson correlation coefficient between predictors and the target.

    Args:
        X: LazyFrame of predictor columns (from the correlation scope).
        y: Target column as a Series.
        min_abs_correlation: Optional floor on the strongest \\|r\\|.

    Returns:
        MetricResult whose ``value`` is the strongest absolute correlation
        found (signed r when there is exactly one predictor, so the direction
        of the relationship isn't lost). ``details['correlations']`` always
        carries the per-predictor coefficients.
    """
    predictors = X.collect()

    if predictors.width == 0:
        return MetricResult(value=None, error="No predictor columns provided.")
    if predictors.height != len(y):
        return MetricResult(
            value=None,
            error=(
                f"Predictor row count ({predictors.height}) does not match "
                f"target length ({len(y)})."
            ),
        )
    if predictors.height < 2:
        return MetricResult(
            value=None,
            error="At least 2 rows are required to compute a correlation.",
        )

    correlations: dict[str, float | None] = {}
    for name in predictors.columns:
        col = predictors.get_column(name)
        if not (col.dtype.is_numeric() and y.dtype.is_numeric()):
            correlations[name] = None
            continue
        # Zero variance on either side leaves r undefined rather than 0.
        # pl.Series has no .corr(); correlation is an expression-level op.
        try:
            r = (
                pl.DataFrame({"_x": col, "_y": y})
                .select(pl.corr("_x", "_y"))
                .item()
            )
        except Exception:
            r = None
        # A constant column yields NaN, not an exception. NaN is not a usable
        # metric value (and serialises badly to JSON), so treat it as undefined.
        if r is None or math.isnan(r):
            correlations[name] = None
        else:
            correlations[name] = round(float(r), 6)

    usable = {k: v for k, v in correlations.items() if v is not None}
    if not usable:
        return MetricResult(
            value=None,
            error="No numeric predictor/target pair produced a defined correlation.",
            details={"correlations": correlations},
        )

    strongest_col = max(usable, key=lambda k: abs(usable[k]))
    strongest = usable[strongest_col]
    # One predictor: report signed r so direction survives. Several: report the
    # strongest magnitude, since a signed "winner" would be misleading.
    value = strongest if len(usable) == 1 else abs(strongest)

    details: dict[str, object] = {
        "correlations": correlations,
        "strongest_predictor": strongest_col,
        "target": y.name,
    }

    if min_abs_correlation is not None and abs(strongest) < min_abs_correlation:
        details["min_abs_correlation"] = min_abs_correlation
        return MetricResult(
            value=value,
            error=(
                f"No predictor reached |r| >= {min_abs_correlation} "
                f"(strongest was '{strongest_col}' at {strongest})."
            ),
            details=details,
        )

    return MetricResult(value=value, details=details)
