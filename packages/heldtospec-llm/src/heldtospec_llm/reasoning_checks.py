# src/metrics/ml/reasoning_checks.py
import re

import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register
class ReasoningQualityAssessmentLLM:
    """(EXPERIMENTAL) Mean of a 1-5 **text-length** score over a reasoning column.

    **No LLM is involved.** The name ends in `_llm` and the metric used to log
    "is experimental and requires LLM client setup", while the implementation
    is, in full::

        score = min(5, max(1, len(reasoning) // 50))

    Nothing in this module imports a provider, opens a connection, or reads an
    API key; the warning asked users to configure something the metric never
    consults, and the name asserts a judgement it does not make. Longer text
    scores higher, so the metric rewards padding and cannot distinguish sound
    reasoning from verbose reasoning.

    `heldtospec.metrics.network.source_validation.ResearchSourceHallucinationProxy`
    in core had exactly this defect and was corrected the same way: state what
    the code does, keep the registered name so existing configs keep loading.
    Renaming would silently break them, which is the failure mode this audit
    keeps finding.

    **The value is on a 1-5 scale, not 0-1.** `min: 0.8` — the natural rule to
    write if you assume a fraction — passes unconditionally, because the lowest
    score this metric can return is 1. Returns `None` when no non-empty string
    is present.
    """

    name = "reasoning_quality_assessment_llm"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        # FIXED: Use collect_schema()
        schema_names = df.collect_schema().names()
        if not schema_names:
            return MetricResult(value=None, details={"count": 0})
        col_name = schema_names[0]  # Expects column of reasoning text strings

        reasonings = (
            df.select(pl.col(col_name)).drop_nulls().collect().to_series().to_list()
        )
        if not reasonings:
            return MetricResult(value=None, details={"count": 0})

        total_score = 0
        count = 0
        for r in reasonings:
            if not isinstance(r, str) or not r.strip():
                continue
            score = min(5, max(1, len(r) // 50))
            total_score += score
            count += 1

        avg_score = round(total_score / count, 2) if count > 0 else None
        return MetricResult(value=avg_score, details={"count": count})


@register(input_mode=MetricInputMode.SLICE)
class ReasoningConsistencyHeuristic:
    # ... (attributes remain the same) ...
    name = "reasoning_consistency_heuristic"
    uncertainty_keywords = [
        r"\b(may|might|could|possibly|potential|perhaps|unclear|uncertain|suggests?)\b",
        r"\b(lack of|limited|insufficient)\s+(data|evidence|proof|validation)\b",
        r"\b(further\s+(research|study|work|validation))\b",
        r"\b(difficult\s+to\s+assess|hard\s+to\s+say)\b",
    ]
    uncertainty_pattern = re.compile("|".join(uncertainty_keywords), re.IGNORECASE)
    high_score_threshold = 7.0

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        required_cols = ["score", "reasoning"]
        # FIXED: Use collect_schema()
        schema_names = df.collect_schema().names()
        if not all(c in schema_names for c in required_cols):
            # Instead of raising, return error result
            return MetricResult(
                value=None,
                error=f"Input for {self.name} must contain columns: {required_cols}",
            )

        try:
            high_score_df = df.filter(
                pl.col("score").cast(pl.Float64, strict=False)
                >= self.high_score_threshold
            ).select(["reasoning"])

            collected_reasonings = (
                high_score_df.collect().get_column("reasoning").drop_nulls().to_list()
            )

            high_score_count = (
                df.filter(
                    pl.col("score").cast(pl.Float64, strict=False)
                    >= self.high_score_threshold
                )
                .collect()
                .height
            )
            contradiction_count = 0

            for text in collected_reasonings:
                if isinstance(text, str) and self.uncertainty_pattern.search(text):
                    contradiction_count += 1

            contradiction_percent = (
                (contradiction_count / high_score_count) * 100.0
                if high_score_count > 0
                else 0.0
            )

            return MetricResult(
                value=round(contradiction_percent, 2),
                details={
                    "high_score_count": high_score_count,
                    "contradiction_keyword_count": contradiction_count,
                },
            )
        except Exception as e:
            from heldtospec.log import logger

            logger.error(f"Error calculating {self.name}: {e}")
            return MetricResult(value=None, error=str(e))
