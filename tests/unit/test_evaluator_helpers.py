# tests/unit/test_evaluator_helpers.py
import logging  # Import logging

import pytest

from quivra.config import ColumnMetricRule
from quivra.evaluator import _metrics_for_col  # Use quivra path


@pytest.fixture
def sample_rules():
    return [
        ColumnMetricRule(cols=["exact_match", "another"], metrics=["metric_A"]),
        ColumnMetricRule(cols=["^prefix_.*$"], metrics=["metric_B", "metric_C"]),
        ColumnMetricRule(cols=[".*_suffix$"], metrics=["metric_D"]),
        ColumnMetricRule(
            cols=[".*malformed[.*"], metrics=["metric_E"]
        ),  # Malformed regex
    ]


@pytest.fixture
def default_metrics_list():
    return ["default_metric"]


def test_metrics_for_col_exact_match(sample_rules, default_metrics_list):
    assert _metrics_for_col("exact_match", sample_rules, default_metrics_list) == [
        "metric_A"
    ]


def test_metrics_for_col_regex_match(sample_rules, default_metrics_list):
    assert _metrics_for_col("prefix_test", sample_rules, default_metrics_list) == [
        "metric_B",
        "metric_C",
    ]
    assert _metrics_for_col("anything_suffix", sample_rules, default_metrics_list) == [
        "metric_D"
    ]


def test_metrics_for_col_no_match(sample_rules, default_metrics_list):
    assert (
        _metrics_for_col("no_match_here", sample_rules, default_metrics_list)
        == default_metrics_list
    )


def test_metrics_for_col_first_match_wins(sample_rules, default_metrics_list):
    rules = [
        ColumnMetricRule(cols=["specific"], metrics=["m_specific"]),
        ColumnMetricRule(cols=["specific", "general"], metrics=["m_general"]),
    ]
    assert _metrics_for_col("specific", rules, default_metrics_list) == ["m_specific"]


def test_metrics_for_col_malformed_regex(sample_rules, default_metrics_list, caplog):
    # Ensure caplog captures logs from the 'quivra' logger at ERROR level
    with caplog.at_level(logging.ERROR, logger="quivra"):
        # Malformed regex should be skipped, should fall back to default or next rule
        assert (
            _metrics_for_col("col_with_malformed[", sample_rules, default_metrics_list)
            == default_metrics_list
        )

        # Check if the specific message is present in the captured records
        assert any(
            "Invalid regex pattern" in record.getMessage()
            and ".*malformed[.*" in record.getMessage()
            for record in caplog.records
            if record.name == "quivra" and record.levelno == logging.ERROR
        ), f"Log message not found in captured records: {caplog.text}"
