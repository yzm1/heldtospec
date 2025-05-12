# tests/unit/test_evaluator_helpers.py
import logging

import pytest

from quivra.config import ColumnMetricRule  # Using new model name
from quivra.evaluator import _metrics_for_col
from quivra.log import logger as quivra_logger  # Import the logger instance


@pytest.fixture
def sample_rules_for_evaluator() -> list[ColumnMetricRule]:  # Added type hint
    return [
        ColumnMetricRule(cols=["exact_match", "another"], metrics=["metric_A"]),
        ColumnMetricRule(cols=["^prefix_.*$"], metrics=["metric_B", "metric_C"]),
        ColumnMetricRule(cols=[".*_suffix$"], metrics=["metric_D"]),
        ColumnMetricRule(
            cols=[".*malformed[.*"], metrics=["metric_E"]
        ),  # Malformed regex
    ]


@pytest.fixture
def default_metrics_for_evaluator() -> list[str]:  # Added type hint
    return ["default_metric"]


def test_metrics_for_col_exact_match(
    sample_rules_for_evaluator: list[ColumnMetricRule],
    default_metrics_for_evaluator: list[str],
):
    assert _metrics_for_col(
        "exact_match", sample_rules_for_evaluator, default_metrics_for_evaluator
    ) == ["metric_A"]


def test_metrics_for_col_regex_match(
    sample_rules_for_evaluator: list[ColumnMetricRule],
    default_metrics_for_evaluator: list[str],
):
    assert _metrics_for_col(
        "prefix_test", sample_rules_for_evaluator, default_metrics_for_evaluator
    ) == ["metric_B", "metric_C"]
    assert _metrics_for_col(
        "anything_suffix", sample_rules_for_evaluator, default_metrics_for_evaluator
    ) == ["metric_D"]


def test_metrics_for_col_no_match(
    sample_rules_for_evaluator: list[ColumnMetricRule],
    default_metrics_for_evaluator: list[str],
):
    assert (
        _metrics_for_col(
            "no_match_here", sample_rules_for_evaluator, default_metrics_for_evaluator
        )
        == default_metrics_for_evaluator
    )


def test_metrics_for_col_first_match_wins(
    default_metrics_for_evaluator: list[str],
):  # Removed sample_rules
    rules = [
        ColumnMetricRule(cols=["specific"], metrics=["m_specific"]),
        ColumnMetricRule(
            cols=["specific", "general"], metrics=["m_general"]
        ),  # This rule won't be hit for "specific"
    ]
    assert _metrics_for_col("specific", rules, default_metrics_for_evaluator) == [
        "m_specific"
    ]


def test_metrics_for_col_malformed_regex(
    sample_rules_for_evaluator: list[ColumnMetricRule],
    default_metrics_for_evaluator: list[str],
    caplog,
):
    # Test that a malformed regex in a rule is skipped and doesn't break processing.
    # The function should log an error and proceed (e.g., fall back to default or next rule).
    with caplog.at_level(
        logging.ERROR, logger=quivra_logger.name
    ):  # Use the imported logger instance's name
        # This column name would match the malformed regex if it were valid
        result = _metrics_for_col(
            "col_with_malformed[text]",
            sample_rules_for_evaluator,
            default_metrics_for_evaluator,
        )
        # Since the malformed rule is skipped, it should fall back to default metrics.
        assert result == default_metrics_for_evaluator

    assert any(
        "Invalid regex pattern" in record.message and ".*malformed[.*" in record.message
        for record in caplog.records
        if record.levelname == "ERROR"
    ), "Expected error log for malformed regex not found."
