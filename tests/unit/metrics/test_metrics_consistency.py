# tests/metrics/test_metrics_consistency.py
import os
import sys

import polars as pl
import pytest

# Add src to path to allow imports
sys.path.append(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src"))
)

from heldtospec.errors import MetricError
from heldtospec.metrics.consistency_checks import JudgeExpertScoreConsistency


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
    # Was `assert result.value is None` - accurate about the behaviour, and
    # the behaviour was wrong: a metric that never produces a value can never
    # be thresholded, so a configured gate on it silently did not exist.
    assert result.value == pytest.approx(0.5)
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


class TestTheMetricCanActuallyGate:
    """It returned `value=None` and put its four numbers in `details` only.

    Thresholds read `value`, so a configured gate on this metric was silently
    never evaluated::

        thresholds: {judge_expert_score_consistency: {max: 0.1}}
        details:    mean_abs_diff 0.5, max_abs_diff 1.0
        result:     no violation, no warning, exit 0

    The value is the *absolute* mean difference, because a signed mean
    cancels: this fixture's judge is high on some rows and low on others, and
    scores mean_diff 0.25 against mean_abs_diff 0.5.
    """

    def test_the_value_is_the_mean_absolute_difference(self, judge_expert_data_lf):
        from heldtospec.metrics.consistency_checks import JudgeExpertScoreConsistency

        result = JudgeExpertScoreConsistency()(judge_expert_data_lf)
        assert result.value == pytest.approx(result.details["mean_abs_diff"])
        assert result.value == pytest.approx(0.5)

    def test_the_signed_mean_would_have_understated_it(self, judge_expert_data_lf):
        """The reason for choosing the absolute one, stated as a test."""
        from heldtospec.metrics.consistency_checks import JudgeExpertScoreConsistency

        details = JudgeExpertScoreConsistency()(judge_expert_data_lf).details
        assert details["mean_diff"] < details["mean_abs_diff"]

    def test_all_four_numbers_are_still_in_details(self, judge_expert_data_lf):
        from heldtospec.metrics.consistency_checks import JudgeExpertScoreConsistency

        details = JudgeExpertScoreConsistency()(judge_expert_data_lf).details
        assert set(details) == {
            "mean_diff",
            "stddev_diff",
            "mean_abs_diff",
            "max_abs_diff",
        }

    def test_a_perfect_judge_scores_zero(self):
        from heldtospec.metrics.consistency_checks import JudgeExpertScoreConsistency

        frame = pl.LazyFrame(
            {"judge_score": [5.0, 6.0], "mean_expert_score": [5.0, 6.0]}
        )
        assert JudgeExpertScoreConsistency()(frame).value == pytest.approx(0.0)

    def test_lower_is_better_so_a_max_rule_fires(self):
        """Pins the direction, the way IC-65 taught."""
        from heldtospec.config import ThresholdRule
        from heldtospec.metrics.consistency_checks import JudgeExpertScoreConsistency
        from heldtospec.validation.thresholds import check_thresholds

        frame = pl.LazyFrame(
            {"judge_score": [5.0, 9.0], "mean_expert_score": [6.0, 6.0]}
        )
        value = JudgeExpertScoreConsistency()(frame).value
        assert value == pytest.approx(2.0)
        violations = check_thresholds(
            [{"metric": "judge_expert_score_consistency", "value": value}],
            {"judge_expert_score_consistency": ThresholdRule(max=0.1)},
            {},
        )
        assert len(violations) == 1
        assert violations[0].threshold_type == "max"


class TestPolarsCountIsNotUsed:
    def test_no_deprecation_warning_is_emitted(self, judge_expert_data_lf):
        """`pl.count()` has warned on every call since Polars 0.20.5."""
        import warnings

        from heldtospec.metrics.consistency_checks import JudgeExpertScoreConsistency

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            JudgeExpertScoreConsistency()(judge_expert_data_lf)
        deprecations = [
            str(w.message) for w in caught if issubclass(w.category, DeprecationWarning)
        ]
        assert not deprecations, deprecations
