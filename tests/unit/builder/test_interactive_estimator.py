from unittest.mock import MagicMock, patch

import pytest

from quivra.builder.interactive import _prompt_estimator
from quivra.config import AnalysisTask, DataSourceDefinition, RootConfig, ThresholdRule


@patch("quivra.builder.interactive.questionary")
@patch("quivra.builder.interactive.get_all_metrics")
@patch("quivra.builder.interactive.get_metric_metadata")
def test_prompt_estimator_success(
    mock_get_metadata, mock_get_all_metrics, mock_questionary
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

    # Mock questionary chain
    # text prompts:
    # 1. "Enter estimator name:" -> "task1"
    # 2. "Min value..." -> "0"
    # 3. "Max value..." -> "100"
    # 4. "Exact match..." -> ""
    mock_questionary.text.return_value.ask.side_effect = ["task1", "0", "100", ""]

    # select prompts:
    # 1. "Select dataset..." -> "ds1"
    # 2. "Select view type..." -> "columns..."
    mock_questionary.select.return_value.ask.side_effect = [
        "ds1",
        "columns (Global Column View)",
    ]

    # checkbox prompts:
    # 1. "Select default metrics..." -> ["metric1"]
    # 2. "Select metrics to add thresholds for..." -> ["metric1"]
    mock_questionary.checkbox.return_value.ask.side_effect = [["metric1"], ["metric1"]]

    # confirm prompts:
    # 1. "Define column-specific metric rules?" -> False
    # 2. "Do you want to define quality thresholds?" -> True
    mock_questionary.confirm.return_value.ask.side_effect = [False, True]

    # Mock _get_available_columns_for_estimator to return empty list to avoid extra prompts
    import quivra.builder.interactive

    print(f"DEBUG: dir(interactive) = {dir(quivra.builder.interactive)}")
    with patch(
        "quivra.builder.interactive._get_available_columns_for_estimator",
        return_value=[],
    ):
        result = _prompt_estimator(config)

    assert isinstance(result, AnalysisTask)
    assert result.name == "task1"
    assert result.default_metrics == ["metric1"]
    assert "metric1" in result.thresholds
    assert result.thresholds["metric1"].min == 0.0
    assert result.thresholds["metric1"].max == 100.0
