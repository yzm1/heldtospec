from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.config import AnalysisTask, DataSourceDefinition
from heldtospec.errors import DataIngestError
from heldtospec.registry import MetricMetadata
from heldtospec.validator import validate_analysis_task, validate_data_source


@pytest.fixture
def mock_schema():
    return pl.Schema({"col1": pl.Int64, "col2": pl.Utf8})


@patch("heldtospec.validator.build_dataset")
def test_validate_data_source_success(mock_build, mock_schema):
    # Setup
    ds = DataSourceDefinition(name="ds1", files=[])
    mock_lf = MagicMock()
    mock_lf.collect_schema.return_value = mock_schema
    mock_build.return_value = mock_lf

    # Execute
    result = validate_data_source(ds, [])

    # Verify
    assert result == mock_schema
    mock_build.assert_called_once_with(ds)


@patch("heldtospec.validator.build_dataset")
def test_validate_data_source_failure(mock_build):
    # Setup
    ds = DataSourceDefinition(name="ds1", files=[])
    mock_build.side_effect = DataIngestError("File not found")

    # Execute
    result = validate_data_source(ds, [])

    # Verify
    assert result is None


@patch("heldtospec.validator.get_all_metrics")
@patch("heldtospec.validator.get_metric_metadata")
def test_validate_analysis_task_success(
    mock_get_metadata, mock_get_metrics, mock_schema
):
    # Setup
    task = AnalysisTask(
        name="task1",
        dataset="ds1",
        default_metrics=["metric1"],
        scope="column_global",
    )
    dataset_schemas = {"ds1": mock_schema}
    all_ds_names = ["ds1"]

    mock_get_metrics.return_value = {"metric1": MagicMock()}
    mock_get_metadata.return_value = MetricMetadata(
        callable=MagicMock(), name="metric1", description="Test metric"
    )

    # Execute
    result = validate_analysis_task(task, dataset_schemas, all_ds_names, [])

    # Verify
    assert result is True


@patch("heldtospec.validator.get_all_metrics")
def test_validate_analysis_task_unknown_dataset(mock_get_metrics):
    # Setup
    task = AnalysisTask(
        name="task1",
        dataset="unknown_ds",
        default_metrics=["metric1"],
        scope="column_global",
    )
    dataset_schemas = {}
    all_ds_names = [
        "ds1"
    ]  # Dataset exists in config but failed validation or something

    # Execute
    result = validate_analysis_task(task, dataset_schemas, all_ds_names, [])

    # Verify
    assert result is False


@patch("heldtospec.validator.get_all_metrics")
@patch("heldtospec.validator.get_metric_metadata")
def test_validate_analysis_task_unknown_metric(
    mock_get_metadata, mock_get_metrics, mock_schema
):
    # Setup
    task = AnalysisTask(
        name="task1",
        dataset="ds1",
        default_metrics=["unknown_metric"],
        scope="column_global",
    )
    dataset_schemas = {"ds1": mock_schema}
    all_ds_names = ["ds1"]

    mock_get_metrics.return_value = {"metric1": MagicMock()}  # unknown_metric not here

    # Execute
    result = validate_analysis_task(task, dataset_schemas, all_ds_names, [])

    # Verify
    assert result is False


@patch("heldtospec.validator.get_all_metrics")
@patch("heldtospec.validator.get_metric_metadata")
def test_validate_analysis_task_missing_column(
    mock_get_metadata, mock_get_metrics, mock_schema
):
    # Setup
    task = AnalysisTask(
        name="task1",
        dataset="ds1",
        default_metrics=["metric1"],
        scope="column_global",
        scope_options={"columns": "col1, missing_col"},
    )
    dataset_schemas = {"ds1": mock_schema}  # Has col1, col2
    all_ds_names = ["ds1"]

    mock_get_metrics.return_value = {"metric1": MagicMock()}
    mock_get_metadata.return_value = MetricMetadata(
        callable=MagicMock(), name="metric1", description="Test metric"
    )

    # Execute
    result = validate_analysis_task(task, dataset_schemas, all_ds_names, [])

    # Verify
    assert result is False
