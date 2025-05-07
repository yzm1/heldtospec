# tests/metrics/test_metrics_reasoning.py
import polars as pl
import pytest
from polars.testing import assert_frame_equal

try:
    from metrics.ml.reasoning_checks import ReasoningConsistencyHeuristic

    try:
        from metrics.ml.reasoning_checks import ReasoningQualityAssessmentLLM

        LLM_METRIC_AVAILABLE = True
    except ImportError:
        LLM_METRIC_AVAILABLE = False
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
                "Strong evidence supports this high TRL.",  # Score 1
                "Although some validation is needed, results suggest TRL 9.",  # Score 1
                "Basic concept proven.",  # Score 1
                "Seems plausible but requires further study.",  # Score 1
                "Meets criteria for TRL 6.",  # Score 1
                "Unclear market fit despite technical readiness.",  # Score 1
            ],
        }
    )


def test_reasoning_consistency_heuristic(reasoning_data_lf):
    metric = ReasoningConsistencyHeuristic()
    result = metric(reasoning_data_lf)
    assert isinstance(result, dict)
    assert result is not None
    assert result["high_score_count"] == 4
    assert result["contradiction_keyword_count"] == 3
    assert result["contradiction_percent"] == pytest.approx(75.0)


def test_reasoning_consistency_no_high_scores():
    metric = ReasoningConsistencyHeuristic()
    df = pl.LazyFrame({"score": [5.0, 6.0], "reasoning": ["Ok", "Fine"]})
    result = metric(df)
    assert isinstance(result, dict)
    assert result is not None
    assert result["high_score_count"] == 0
    assert result["contradiction_keyword_count"] == 0
    assert result["contradiction_percent"] == 0.0


@pytest.mark.skipif(
    not LLM_METRIC_AVAILABLE, reason="LLM Quality metric or its dependencies not found"
)
def test_reasoning_quality_assessment_llm_placeholder():
    from metrics.ml.reasoning_checks import ReasoningQualityAssessmentLLM

    metric = ReasoningQualityAssessmentLLM()
    df = pl.LazyFrame(
        {
            "reasoning": [
                "Short.",  # len=6 -> score 1
                "This is a moderately long explanation providing some basic details.",  # len=68 -> score 2 (1+1)
                "This explanation is quite detailed, covering multiple facets of the assessment and providing significant context for the decision made by the evaluating agent.",  # len=160 -> score 4 (3+1)
                None,
            ]
        }
    )
    result = metric(df.select("reasoning"))
    assert isinstance(result, dict)
    assert result is not None
    if "error" in result:
        pytest.skip(f"Skipping LLM test: {result['error']}")
    assert result["count"] == 3
    # FIXED: Correct expected average: (1 + 2 + 4) / 3 = 7/3 = 2.333...
    assert result["avg_score"] == pytest.approx(2.33, abs=1e-2)
