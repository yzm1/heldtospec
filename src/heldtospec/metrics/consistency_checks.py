# metrics/consistency_checks.py


import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.errors import MetricError
from heldtospec.log import logger  # Import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register
class JudgeExpertScoreConsistency:
    """Mean absolute difference between the judge score and the mean expert score.

    Returns the **mean absolute** difference as the value: lower is better, so
    a threshold on this metric is a `max:` rule.

    Absolute rather than signed, because a signed mean cancels. A judge who is
    a point high on half the rows and a point low on the other half scores
    `mean_diff = 0.17` while `mean_abs_diff = 0.5` - the signed number would
    call that agreement.

    `details` carries all four numbers - `mean_diff`, `stddev_diff`,
    `mean_abs_diff`, `max_abs_diff`. It used to carry them and return
    `value=None`, which meant a configured threshold on this metric was
    silently never evaluated::

        thresholds: {judge_expert_score_consistency: {max: 0.1}}
        -> details show mean_abs_diff 0.5 and max_abs_diff 1.0
        -> no violation, no warning, exit 0

    Returns None only when the input is empty.
    """

    name = "judge_expert_score_consistency"
    input_mode = MetricInputMode.SLICE

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        required_cols = ["judge_score", "mean_expert_score"]
        schema_cols = df.collect_schema().names()  # Avoid warning
        if not all(c in schema_cols for c in required_cols):
            raise MetricError(
                f"Input for {self.name} must contain columns: {required_cols}. Found: {schema_cols}"
            )

        try:
            # Perform calculation only if frame is not empty
            # `pl.len()`: `pl.count()` has been deprecated since Polars
            # 0.20.5 and warned on every call. The rest of the codebase
            # already uses `pl.len()`.
            if df.select(pl.len()).collect().item() == 0:
                logger.info(f"Metric {self.name} received empty input. Returning None.")
                return MetricResult(value=None)  # Return None for empty input

            diff_df = (
                df.with_columns(
                    (
                        pl.col("judge_score").cast(pl.Float64, strict=False)
                        - pl.col("mean_expert_score").cast(pl.Float64, strict=False)
                    ).alias("score_diff")
                )
                .select(
                    pl.col("score_diff").mean().alias("mean_diff"),
                    pl.col("score_diff").std().alias("stddev_diff"),
                    pl.col("score_diff").abs().mean().alias("mean_abs_diff"),
                    pl.col("score_diff").abs().max().alias("max_abs_diff"),
                )
                .collect()
            )

            # Collect should not be empty if input wasn't empty, but check just in case
            if diff_df.is_empty():
                return MetricResult(value=None)

            # Convert single row DataFrame to dict
            result_dict = diff_df.to_dicts()[0]
            return MetricResult(
                value=result_dict.get("mean_abs_diff"), details=result_dict
            )

        except Exception as e:
            logger.error(f"Error calculating {self.name}: {e}")
            return MetricResult(value=None, error=str(e))
