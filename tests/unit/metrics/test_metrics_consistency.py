# tests/metrics/test_metrics_consistency.py
import os
import sys

import polars as pl
import pytest

# Add src to path to allow imports
sys.path.append(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src"))
)

from metrics.consistency_checks import JudgeExpertScoreConsistency
from quivra.errors import MetricError


@pytest.fixture
def judge_expert_data_lf():
    return pl.LazyFrame(
        {
            "run_id": [1, 1, 2, 2, 3],
            "tech_id": ["T1", "T2", "T1", "T2", "T1"],
            "judge_score": [7, 5, 8, 6, None],
            "mean_expert_score": [6.5, 5.5, 7.0, 6.0, 8.0],
        }
    )


def test_judge_expert_consistency(judge_expert_data_lf):
    metric = JudgeExpertScoreConsistency()
    result = metric(judge_expert_data_lf)
    assert result.value is None
    assert isinstance(result.details, dict)
    assert result.details["mean_diff"] == pytest.approx(0.25)
    assert result.details["mean_abs_diff"] == pytest.approx(0.5)
    assert result.details["max_abs_diff"] == pytest.approx(1.0)
    assert result.details["stddev_diff"] == pytest.approx(
        pl.Series([0.5, -0.5, 1.0, 0.0]).std()
    )


def test_judge_expert_consistency_missing_cols(judge_expert_data_lf):
    metric = JudgeExpertScoreConsistency()
    with pytest.raises(MetricError, match="must contain columns"):  # Keep check
        metric(judge_expert_data_lf.select("judge_score"))


def test_judge_expert_consistency_empty(judge_expert_data_lf):
    metric = JudgeExpertScoreConsistency()
    result = metric(judge_expert_data_lf.filter(pl.lit(False)))
    assert result.value is None
    assert result.details == {}


def test_judge_expert_consistency_with_exception(monkeypatch):
    """Test error handling in JudgeExpertScoreConsistency."""
    metric = JudgeExpertScoreConsistency()

    # Create a valid DataFrame
    df = pl.LazyFrame({"judge_score": [7, 5, 8], "mean_expert_score": [6.5, 5.5, 7.0]})

    # Mock collect to raise an exception
    original_collect = pl.LazyFrame.collect

    def mock_collect(self):
        # Only raise on the first collect call (the count check)
        if "count" not in str(self):
            raise RuntimeError("Simulated collection failure")
        return original_collect(self)

    monkeypatch.setattr(pl.LazyFrame, "collect", mock_collect)

    result = metric(df)
    # Should return None on error
    assert result.value is None
    assert result.error is not None
