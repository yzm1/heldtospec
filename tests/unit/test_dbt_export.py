"""Tests for dbt export functionality."""

import tempfile
from pathlib import Path

import pytest
import yaml

from quivra.cli.dbt import DbtExporter
from quivra.config import RootConfig
from quivra.config.models import (
    AnalysisTask,
    ColumnMetricRule,
    DataSourceDefinition,
    FileSource,
    ParameterizedMetric,
)


@pytest.fixture
def sample_config():
    """Create a sample config for testing."""
    return RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="test_source",
                files=[FileSource(alias="main", path="test.csv")],
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="test_task",
                data_source_name="test_source",
                scope="each_column",
                column_metrics=[
                    ColumnMetricRule(
                        cols=["col1"], metrics=["column_not_null", "column_unique"]
                    ),
                    ColumnMetricRule(
                        cols=["col2"],
                        metrics=[
                            ParameterizedMetric(
                                name="column_accepted_values",
                                parameters={"values": ["a", "b", "c"]},
                            )
                        ],
                    ),
                ],
            )
        ],
    )


def test_export_creates_valid_yaml_structure(sample_config):
    """Test that export creates a valid dbt schema.yml structure."""
    exporter = DbtExporter(sample_config)
    result = exporter.export()

    assert "version" in result
    assert result["version"] == 2
    assert "models" in result
    assert len(result["models"]) == 1


def test_export_not_null_metric(sample_config):
    """Test exporting column_not_null to dbt not_null test."""
    exporter = DbtExporter(sample_config)
    result = exporter.export()

    model = result["models"][0]
    assert model["name"] == "test_source"

    col1 = next(c for c in model["columns"] if c["name"] == "col1")
    assert "not_null" in col1["tests"]


def test_export_unique_metric(sample_config):
    """Test exporting column_unique to dbt unique test."""
    exporter = DbtExporter(sample_config)
    result = exporter.export()

    model = result["models"][0]
    col1 = next(c for c in model["columns"] if c["name"] == "col1")
    assert "unique" in col1["tests"]


def test_export_accepted_values(sample_config):
    """Test exporting column_accepted_values to dbt accepted_values test."""
    exporter = DbtExporter(sample_config)
    result = exporter.export()

    model = result["models"][0]
    col2 = next(c for c in model["columns"] if c["name"] == "col2")

    # Find the accepted_values test
    accepted_values_test = next(
        t for t in col2["tests"] if isinstance(t, dict) and "accepted_values" in t
    )
    assert accepted_values_test["accepted_values"]["values"] == ["a", "b", "c"]


def test_unmapped_metric_warning(sample_config):
    """Test that unmappable metrics generate warnings."""
    # Add an unmappable metric
    sample_config.analysis_tasks[0].column_metrics.append(
        ColumnMetricRule(cols=["col3"], metrics=["some_unmappable_metric"])
    )

    exporter = DbtExporter(sample_config)
    result = exporter.export()

    # Check that unmapped metrics were recorded
    assert len(exporter.unmapped_metrics) == 1
    assert exporter.unmapped_metrics[0]["metric"] == "some_unmappable_metric"
    assert exporter.unmapped_metrics[0]["column"] == "col3"


def test_multiple_columns_same_metrics(sample_config):
    """Test exporting metrics applied to multiple columns."""
    exporter = DbtExporter(sample_config)
    result = exporter.export()

    model = result["models"][0]
    # Both col1 should have tests
    col1 = next(c for c in model["columns"] if c["name"] == "col1")
    assert len(col1["tests"]) == 2


def test_dbt_version_1():
    """Test exporting with dbt schema version 1."""
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="test_source",
                files=[FileSource(alias="main", path="test.csv")],
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="test_task",
                data_source_name="test_source",
                scope="each_column",
                column_metrics=[
                    ColumnMetricRule(cols=["col1"], metrics=["column_not_null"])
                ],
            )
        ],
    )

    exporter = DbtExporter(config, dbt_version=1)
    result = exporter.export()

    assert result["version"] == 1


def test_export_to_file():
    """Test exporting to a YAML file."""
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="test_source",
                files=[FileSource(alias="main", path="test.csv")],
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="test_task",
                data_source_name="test_source",
                scope="each_column",
                column_metrics=[
                    ColumnMetricRule(cols=["col1"], metrics=["column_not_null"])
                ],
            )
        ],
    )

    exporter = DbtExporter(config)
    schema = exporter.export()

    with tempfile.NamedTemporaryFile(mode="w", suffix=".yml", delete=False) as f:
        yaml.dump(schema, f)
        temp_path = f.name

    try:
        # Verify file was written and is valid YAML
        with open(temp_path) as f:
            loaded = yaml.safe_load(f)
            assert loaded["version"] == 2
            assert len(loaded["models"]) == 1
    finally:
        Path(temp_path).unlink()


def test_no_column_metrics_returns_none():
    """Test that tasks without column metrics don't generate models."""
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="test_source",
                files=[FileSource(alias="main", path="test.csv")],
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="test_task",
                data_source_name="test_source",
                scope="table",
                # No column_metrics
            )
        ],
    )

    exporter = DbtExporter(config)
    result = exporter.export()

    # Should have no models if no column metrics
    assert len(result["models"]) == 0
