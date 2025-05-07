# tests/metrics/test_metrics_reasoning.py
import polars as pl
import pytest
from polars.testing import assert_frame_equal

# FIXED: Corrected import path assuming src layout
try:
    from metrics.ml.reasoning_checks import (
        ReasoningConsistencyHeuristic,  # , ReasoningQualityAssessmentLLM
    )

    METRICS_REASONING_AVAILABLE = True
except ImportError:
    METRICS_REASONING_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not METRICS_REASONING_AVAILABLE, reason="Reasoning check metrics not found"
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
    assert isinstance(result, dict)
    # FIXED: Check result is not None before subscripting
    assert result is not None
    assert result["high_score_count"] == 4
    assert result["contradiction_keyword_count"] == 3
    assert result["contradiction_percent"] == pytest.approx(75.0)


def test_reasoning_consistency_no_high_scores():
    metric = ReasoningConsistencyHeuristic()
    df = pl.LazyFrame({"score": [5.0, 6.0], "reasoning": ["Ok", "Fine"]})
    result = metric(df)
    assert isinstance(result, dict)
    # FIXED: Check result is not None before subscripting
    assert result is not None
    assert result["high_score_count"] == 0
    assert result["contradiction_keyword_count"] == 0
    assert result["contradiction_percent"] == 0.0


def test_reasoning_quality_assessment_llm_placeholder():
    # FIXED: Corrected import path check
    try:
        # Assuming src layout
        from metrics.ml.reasoning_checks import ReasoningQualityAssessmentLLM
    except ImportError:
        pytest.skip("LLM Quality metric not found")

    metric = ReasoningQualityAssessmentLLM()
    df = pl.LazyFrame(
        {
            "reasoning": [
                "Short.",
                "This is a moderately long explanation providing some basic details.",
                "This explanation is quite detailed, covering multiple facets of the assessment and providing significant context for the decision made by the evaluating agent.",
                None,
            ]
        }
    )
    result = metric(df.select("reasoning"))  # Pass only the reasoning column
    assert isinstance(result, dict)
    # FIXED: Check result is not None before subscripting
    assert result is not None
    assert result["count"] == 3
    assert result["avg_score"] == pytest.approx(2.33, 0.01)
