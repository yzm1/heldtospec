from unittest.mock import MagicMock, patch

import pytest

from quivra.builder.steps.analysistask import prompt_estimator
from quivra.config import AnalysisTask, DataSourceDefinition, RootConfig, ThresholdRule


@patch("quivra.builder.steps.metrics.questionary")
@patch("quivra.builder.steps.analysistask.questionary")
@patch("quivra.builder.steps.analysistask.get_all_metrics")
@patch("quivra.builder.steps.metrics.get_metric_metadata")
def test_prompt_estimator_success(
    mock_get_metadata, mock_get_all_metrics, mock_q_task, mock_q_metrics
):
    # Setup config
    ds = DataSourceDefinition(name="ds1", files=[])
    config = RootConfig(data_sources=[ds])

    # Mock metrics
    mock_get_all_metrics.return_value = {"metric1": None, "metric2": None}

    # Mock metadata (no params)
    mock_metadata = MagicMock()
    mock_metadata.parameters = None
    mock_get_metadata.return_value = mock_metadata

    # --- Setup Prompts ---

    # Task Prompts (analysistask.py)
    # 1. Text: "Enter estimator name:" -> "task1"
    mock_q_task.text.return_value.ask.side_effect = ["task1"]

    # 2. Select: "Select dataset..." -> "ds1"
    # 3. Select: "Select view type..." -> "columns (Global Column View)"
    mock_q_task.select.return_value.ask.side_effect = [
        "ds1",
        "columns (Global Column View)",
    ]

    # 4. Checkbox: "Select default metrics..." -> ["metric1"]
    mock_q_task.checkbox.return_value.ask.side_effect = [["metric1"]]

    # 5. Confirm: "Define column-specific metric rules?" -> False
    mock_q_task.confirm.return_value.ask.side_effect = [False]

    # Metrics Prompts (metrics.py)
    # 6. Confirm: "Do you want to define quality thresholds?" -> True
    mock_q_metrics.confirm.return_value.ask.side_effect = [True]

    # 7. Checkbox: "Select metrics to add thresholds for..." -> ["metric1"]
    mock_q_metrics.checkbox.return_value.ask.side_effect = [["metric1"]]

    # 8. Text: "Min value..." -> "0"
    # 9. Text: "Max value..." -> "100"
    # 10. Text: "Exact match..." -> ""
    mock_q_metrics.text.return_value.ask.side_effect = ["0", "100", ""]

    # Mock _get_available_columns_for_estimator to return empty list
    with patch(
        "quivra.builder.steps.analysistask._get_available_columns_for_estimator",
        return_value=[],
    ):
        result = prompt_estimator(config)

    assert isinstance(result, AnalysisTask)
    assert result.name == "task1"
    assert result.default_metrics == ["metric1"]
    assert "metric1" in result.thresholds
    assert result.thresholds["metric1"].min == 0.0
    assert result.thresholds["metric1"].max == 100.0
