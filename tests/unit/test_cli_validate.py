from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.config import (
    AnalysisTask,
    ColumnMetricRule,
    DataSourceDefinition,
    RootConfig,
)
from heldtospec.errors import DataIngestError
from heldtospec.registry import MetricMetadata
from heldtospec.validator import validate_config


@pytest.fixture
def valid_config():
    return RootConfig(
        datasets=[DataSourceDefinition(name="ds1", files=[])],
        analysis_tasks=[
            AnalysisTask(
                name="task1",
                dataset="ds1",
                default_metrics=["metric1"],
                scope="column_global",
            )
        ],
    )


@patch("heldtospec.validator.build_dataset")
@patch("heldtospec.validator.get_all_metrics")
@patch("heldtospec.validator.get_metric_metadata")
def test_validate_config_success(
    mock_get_metadata, mock_get_metrics, mock_build, valid_config
):
    # Mock dataset schema
    mock_lf = MagicMock()
    mock_lf.collect_schema.return_value = pl.Schema({"col1": pl.Int64})
    mock_build.return_value = mock_lf

    # Mock metric registry
    mock_get_metrics.return_value = {"metric1": MagicMock()}

    # Mock metric metadata (no param_schema for simple metric)
    mock_metadata = MetricMetadata(
        callable=MagicMock(), name="metric1", description="Test metric"
    )
    mock_get_metadata.return_value = mock_metadata

    assert validate_config(valid_config).summary.status == "passed"


@patch("heldtospec.validator.build_dataset")
@patch("heldtospec.validator.get_all_metrics")
@patch("heldtospec.validator.get_metric_metadata")
def test_validate_config_dataset_fail(
    mock_get_metadata, mock_get_metrics, mock_build, valid_config
):
    mock_get_metrics.return_value = {"metric1": MagicMock()}
    mock_metadata = MetricMetadata(
        callable=MagicMock(), name="metric1", description="Test metric"
    )
    mock_get_metadata.return_value = mock_metadata
    mock_build.side_effect = DataIngestError("File not found")

    assert validate_config(valid_config).summary.status != "passed"


@patch("heldtospec.validator.build_dataset")
@patch("heldtospec.validator.get_all_metrics")
@patch("heldtospec.validator.get_metric_metadata")
def test_validate_config_unknown_dataset(
    mock_get_metadata, mock_get_metrics, mock_build, valid_config
):
    mock_get_metrics.return_value = {"metric1": MagicMock()}
    mock_metadata = MetricMetadata(
        callable=MagicMock(), name="metric1", description="Test metric"
    )
    mock_get_metadata.return_value = mock_metadata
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
            scope="column_global",
        )
    )

    assert validate_config(valid_config).summary.status != "passed"


@patch("heldtospec.validator.build_dataset")
@patch("heldtospec.validator.get_all_metrics")
@patch("heldtospec.validator.get_metric_metadata")
def test_validate_config_unknown_metric(
    mock_get_metadata, mock_get_metrics, mock_build, valid_config
):
    # Mock dataset build success
    mock_lf = MagicMock()
    mock_lf.collect_schema.return_value = pl.Schema({"col1": pl.Int64})
    mock_build.return_value = mock_lf

    # Mock metric registry to fail for 'metric1'
    mock_get_metrics.return_value = {}  # Empty registry

    assert validate_config(valid_config).summary.status != "passed"


@patch("heldtospec.validator.build_dataset")
@patch("heldtospec.validator.get_all_metrics")
@patch("heldtospec.validator.get_metric_metadata")
def test_validate_config_missing_column(
    mock_get_metadata, mock_get_metrics, mock_build, valid_config
):
    # Mock dataset schema with 'col1'
    mock_lf = MagicMock()
    mock_lf.collect_schema.return_value = pl.Schema({"col1": pl.Int64})
    mock_build.return_value = mock_lf

    # Mock metric registry
    mock_get_metrics.return_value = {"metric1": MagicMock()}
    mock_metadata = MetricMetadata(
        callable=MagicMock(), name="metric1", description="Test metric"
    )
    mock_get_metadata.return_value = mock_metadata

    # The dataset only has 'col1', but the task asks for 'missing_col'.
    config = RootConfig(
        datasets=[DataSourceDefinition(name="ds1", files=[])],
        analysis_tasks=[
            AnalysisTask(
                name="task1",
                dataset="ds1",
                scope="column_global",
                column_metrics=[
                    ColumnMetricRule(cols=["missing_col"], metrics=["metric1"])
                ],
            )
        ],
    )

    report = validate_config(config)

    assert report.summary.status != "passed", (
        "validating a config that references a column absent from the schema "
        "must not report success"
    )
    assert "missing_col" in str(report), (
        "the report should name the offending column so it's actionable"
    )
