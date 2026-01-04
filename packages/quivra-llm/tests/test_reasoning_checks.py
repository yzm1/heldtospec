# tests/metrics/test_metrics_reasoning.py
import os
import sys

import polars as pl
import pytest

# Add src to path to allow imports
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))
sys.path.append(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src"))
)

from quivra_llm.reasoning_checks import (
    ReasoningConsistencyHeuristic,
    ReasoningQualityAssessmentLLM,
)


@pytest.fixture
def reasoning_data_lf():
    return pl.LazyFrame(
        {
            "score": [8.0, 9.0, 5.0, 7.5, 6.0, 8.5],
            "reasoning": [
                "Strong evidence supports this high TRL.",
                "Although some validation is needed, results suggest TRL 9.",
                "Basic concept proven.",
                "Seems plausible but requires further study.",
                "Meets criteria for TRL 6.",
                "Unclear market fit despite technical readiness.",
            ],
        }
    )


def test_reasoning_consistency_heuristic(reasoning_data_lf):
    metric = ReasoningConsistencyHeuristic()
    result = metric(reasoning_data_lf)

    # Updated for MetricResult
    assert result.value is not None
    assert result.details["high_score_count"] == 4
    assert result.details["contradiction_keyword_count"] == 3
    assert result.value == pytest.approx(75.0)


def test_reasoning_consistency_no_high_scores():
    metric = ReasoningConsistencyHeuristic()
    df = pl.LazyFrame({"score": [5.0, 6.0], "reasoning": ["Ok", "Fine"]})
    result = metric(df)

    # Updated for MetricResult
    assert result.value is not None
    assert result.details["high_score_count"] == 0
    assert result.details["contradiction_keyword_count"] == 0
    assert result.value == 0.0


def test_reasoning_quality_assessment_llm_placeholder():
    metric = ReasoningQualityAssessmentLLM()
    df = pl.LazyFrame(
        {
            "reasoning": [
                "Short.",  # len=6 -> score 1
                "This is a moderately long explanation providing some basic details.",  # len=68 -> score 1
                "This explanation is quite detailed, covering multiple facets of the assessment and providing significant context for the decision made by the evaluating agent.",  # len=160 -> score 3
                None,
            ]
        }
    )
    result = metric(df.select("reasoning"))

    # Updated for MetricResult
    if result.error:
        pytest.skip(f"Skipping LLM test: {result.error}")

    assert result.details["count"] == 3
    # Avg: (1 + 1 + 3) / 3 = 1.67
    assert result.value == pytest.approx(1.67, abs=1e-2)
