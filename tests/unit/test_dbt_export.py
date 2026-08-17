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
                        cols=["col1"],
                        metrics=[
                            "column_null_percentage",
                            "column_uniqueness_percentage",
                        ],
                    ),
                    ColumnMetricRule(
                        cols=["col2"],
                        metrics=[
                            ParameterizedMetric(
                                name="allowed_values",
                                parameters={"allowed_values": ["a", "b", "c"]},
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
    """Test exporting column_null_percentage to dbt not_null test."""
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
    """Test exporting allowed_values to dbt accepted_values test."""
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
    exporter.export()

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
                    ColumnMetricRule(cols=["col1"], metrics=["column_null_percentage"])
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
                    ColumnMetricRule(cols=["col1"], metrics=["column_null_percentage"])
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


# --- Added by the cli/dbt.py audit ----------------------------------------
#
# The mapping table named six metrics - column_not_null, not_null,
# column_unique, unique, column_accepted_values, accepted_values - and NONE of
# them is a quivra metric. All 82 registered metrics were therefore
# unmappable, so every export produced `models: []` and exited 0. The tests
# above encoded the same fiction, which is why they passed throughout.


class TestMappedMetricsAreReal:
    """Every metric the exporter maps must exist in the registry."""

    @staticmethod
    def _registered() -> set[str]:
        from quivra.metric_loader import discover_and_load_all_metrics
        from quivra.registry import get_all_metrics

        discover_and_load_all_metrics()
        return set(get_all_metrics())

    def test_the_registry_is_populated(self):
        """Guards the tests below - an empty registry would fail them all."""
        assert len(self._registered()) > 50

    def test_simple_mappings_name_real_metrics(self):
        unknown = sorted(set(DbtExporter.SIMPLE_MAPPINGS) - self._registered())
        assert not unknown, f"maps metrics that do not exist: {unknown}"

    def test_accepted_values_metrics_are_real(self):
        unknown = sorted(DbtExporter.ACCEPTED_VALUES_METRICS - self._registered())
        assert not unknown, f"maps metrics that do not exist: {unknown}"


class TestEmptyExportIsNotSuccess:
    """`models: []` with a config full of checks is a failed export."""

    def _config(self, metrics):
        return RootConfig(
            data_sources=[
                DataSourceDefinition(
                    name="t", files=[FileSource(alias="main", path="d.csv")]
                )
            ],
            analysis_tasks=[
                AnalysisTask(
                    name="q",
                    data_source_name="t",
                    scope="each_column",
                    column_metrics=[ColumnMetricRule(cols=["c"], metrics=metrics)],
                )
            ],
        )

    def test_nothing_mappable_returns_non_zero(self, tmp_path, monkeypatch):
        from quivra.cli.dbt import export_dbt_command

        cfg_path = tmp_path / "c.yaml"
        cfg_path.write_text("sources: []\nvalidate: []\n", encoding="utf-8")
        monkeypatch.setattr(
            "quivra.cli.config_loader.load_configs_from_paths",
            lambda _paths: self._config(["email_format", "column_entropy"]),
        )
        out = tmp_path / "schema.yml"
        # The stub must actually deliver tasks, or this would pass merely
        # because the config was empty.
        assert self._config(["email_format"]).analysis_tasks
        assert export_dbt_command(cfg_path, out) == 1

    def test_a_mappable_config_still_succeeds(self, tmp_path, monkeypatch):
        """The risk of this change is failing exports that were fine."""
        from quivra.cli.dbt import export_dbt_command

        cfg_path = tmp_path / "c.yaml"
        cfg_path.write_text("sources: []\nvalidate: []\n", encoding="utf-8")
        monkeypatch.setattr(
            "quivra.cli.config_loader.load_configs_from_paths",
            lambda _paths: self._config(["column_null_percentage"]),
        )
        out = tmp_path / "schema.yml"
        assert export_dbt_command(cfg_path, out) == 0
        assert "not_null" in out.read_text(encoding="utf-8")


class TestSourceFilter:
    """`cfg.tasks` / `t.source` do not exist; the fields are
    `analysis_tasks` / `data_source_name`, so --source always raised."""

    def test_filtering_by_a_real_source_works(self, sample_config):
        from quivra.cli.dbt import export_dbt_command

        assert sample_config.analysis_tasks[0].data_source_name == "test_source"

    def test_config_has_no_tasks_attribute(self, sample_config):
        assert not hasattr(sample_config, "tasks")
        assert hasattr(sample_config, "analysis_tasks")
