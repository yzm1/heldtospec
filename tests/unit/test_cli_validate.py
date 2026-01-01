import pytest
from unittest.mock import patch, MagicMock
import polars as pl

from quivra.config import RootConfig, DataSourceDefinition, AnalysisTask
from quivra.validator import validate_config
from quivra.errors import DataIngestError

@pytest.fixture
def valid_config():
    return RootConfig(
        datasets=[
            DataSourceDefinition(name="ds1", files=[])
        ],
        analysis_tasks=[
            AnalysisTask(
                name="task1",
                dataset="ds1",
                default_metrics=["metric1"],
                view="column_global"
            )
        ]
    )

@patch("quivra.validator.build_dataset")
@patch("quivra.validator.get_all_metrics")
def test_validate_config_success(mock_get_metrics, mock_build, valid_config):
    # Mock dataset schema
    mock_lf = MagicMock()
    mock_lf.collect_schema.return_value = pl.Schema({"col1": pl.Int64})
    mock_build.return_value = mock_lf
    
    # Mock metric registry
    mock_get_metrics.return_value = {"metric1": MagicMock()}
    
    assert validate_config(valid_config) is True

@patch("quivra.validator.build_dataset")
@patch("quivra.validator.get_all_metrics")
def test_validate_config_dataset_fail(mock_get_metrics, mock_build, valid_config):
    mock_get_metrics.return_value = {"metric1": MagicMock()}
    mock_build.side_effect = DataIngestError("File not found")
    
    assert validate_config(valid_config) is False

@patch("quivra.validator.build_dataset")
@patch("quivra.validator.get_all_metrics")
def test_validate_config_unknown_dataset(mock_get_metrics, mock_build, valid_config):
    mock_get_metrics.return_value = {"metric1": MagicMock()}
    # Mock dataset build success for the existing dataset
    mock_lf = MagicMock()
    mock_lf.collect_schema.return_value = pl.Schema({"col1": pl.Int64})
    mock_build.return_value = mock_lf
    
    # Add a task with unknown dataset
    valid_config.analysis_tasks.append(
        AnalysisTask(
            name="task2",
            dataset="unknown_ds",
            default_metrics=["metric1"],
            view="column_global"
        )
    )
    
    assert validate_config(valid_config) is False

@patch("quivra.validator.build_dataset")
@patch("quivra.validator.get_all_metrics")
def test_validate_config_unknown_metric(mock_get_metrics, mock_build, valid_config):
    # Mock dataset build success
    mock_lf = MagicMock()
    mock_lf.collect_schema.return_value = pl.Schema({"col1": pl.Int64})
    mock_build.return_value = mock_lf
    
    # Mock metric registry to fail for 'metric1'
    mock_get_metrics.return_value = {} # Empty registry
    
    assert validate_config(valid_config) is False

@patch("quivra.validator.build_dataset")
@patch("quivra.validator.get_all_metrics")
def test_validate_config_missing_column(mock_get_metrics, mock_build, valid_config):
    # Mock dataset schema with 'col1'
    mock_lf = MagicMock()
    mock_lf.collect_schema.return_value = pl.Schema({"col1": pl.Int64})
    mock_build.return_value = mock_lf
    
    # Mock metric registry
    mock_get_metrics.return_value = {"metric1": MagicMock()}
    
    # Task references missing column in view options
    valid_config.analysis_tasks[0].strategy_options = {"columns": "col1, missing_col"}
    
    assert validate_config(valid_config) is False
