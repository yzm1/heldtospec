# metrics/consistency_checks.py


import polars as pl

from quivra.errors import MetricError
from quivra.log import logger  # Import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


@register
class JudgeExpertScoreConsistency:
    """Calculates stats on the difference between Judge score and mean Expert score."""

    name = "judge_expert_score_consistency"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        required_cols = ["judge_score", "mean_expert_score"]
        schema_cols = df.collect_schema().names()  # Avoid warning
        if not all(c in schema_cols for c in required_cols):
            raise MetricError(
                f"Input for {self.name} must contain columns: {required_cols}. Found: {schema_cols}"
            )

        try:
            # Perform calculation only if frame is not empty
            if df.select(pl.count()).collect().item() == 0:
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
            return MetricResult(value=None, details=result_dict)

        except Exception as e:
            logger.error(f"Error calculating {self.name}: {e}")
            return MetricResult(value=None, error=str(e))
