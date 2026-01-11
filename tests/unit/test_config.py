# tests/unit/test_config.py
import pytest
import yaml
from pydantic import ValidationError

from quivra.config import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    JoinRule,
    RootConfig,
    ThresholdRule,
    ValidatorConfig,
)


# --- AnalysisTask Validation ---
def test_analysistask_basic_structure_with_aliases():
    task = AnalysisTask(
        name="task1",
        data_source_name="ds1",
        scope="column_global",
        scope_options={},
        default_metrics=["metric1"],
    )
    assert task.name == "task1"
    assert task.data_source_name == "ds1"
    assert task.scope == "column_global"


def test_analysistask_basic_structure_direct_names():
    task = AnalysisTask(
        name="task_direct",
        data_source_name="ds_direct",
        scope="slice_aggregate",
        scope_options={"column_range": "a,b"},
        default_metrics=["metric2"],
    )
    assert task.data_source_name == "ds_direct"
    assert task.scope == "slice_aggregate"


def test_analysistask_with_scope_options():
    task = AnalysisTask(
        name="task_grouped",
        data_source_name="ds1",
        scope="grouped_column_iterative",
        scope_options={"id_col": "user_id", "order_col": "timestamp"},
        default_metrics=["metric1"],
    )
    assert task.scope_options["id_col"] == "user_id"


def test_analysistask_invalid_view_name():
    with pytest.raises(ValidationError) as excinfo:
        AnalysisTask(
            name="task_invalid_view",
            data_source_name="ds1",
            scope="non_existent_view_strategy",
            scope_options={},
            default_metrics=[],
            column_metrics=[],
        )
    error_str = str(excinfo.value)
    assert "scope" in error_str
    assert "Input should be" in error_str
    assert "input_value='non_existent_view_strategy'" in error_str


# --- FileSource Tests ---
def test_filesource_basic():
    fs = FileSource(alias="f1", path="data/file.csv")
    assert fs.alias == "f1"
    assert fs.path == "data/file.csv"


def test_filesource_with_options():
    fs = FileSource(
        alias="f2",
        path="data/file.json",
        cols=["col_a", "col_b"],
        rename={"col_a": "new_a"},
        row_query="new_a > 10",
        data_path="results.items",
        json_columns_to_normalize=["details"],
    )
    assert fs.cols == ["col_a", "col_b"]
    assert fs.rename == {"col_a": "new_a"}
    assert fs.row_filter == "new_a > 10"  # row_query is an alias for row_filter
    assert fs.data_path == "results.items"
    assert fs.json_columns_to_normalize == ["details"]


# --- DataSourceDefinition Tests ---
def test_datasourcedefinition_basic():
    ds_def = DataSourceDefinition(
        name="my_data", files=[FileSource(alias="f", path="p.csv")]
    )
    assert ds_def.name == "my_data"
    assert len(ds_def.files) == 1


def test_datasourcedefinition_with_join():
    ds_def = DataSourceDefinition(
        name="joined_data",
        files=[
            FileSource(alias="left_f", path="left.csv"),
            FileSource(alias="right_f", path="right.csv"),
        ],
        join=[JoinRule(left="left_f.id", right="right_f.id", how="inner")],
    )
    assert ds_def.join[0].how == "inner"
    assert ds_def.join[0].left == "left_f.id"


# --- RootConfig Merge ---
def test_rootconfig_merge():
    c1 = RootConfig(
        data_sources=[
            DataSourceDefinition(name="d1", files=[FileSource(alias="f1", path="p1")])
        ],
        analysis_tasks=[
            AnalysisTask(
                name="e1",
                data_source_name="d1",
                scope="column_global",
                default_metrics=[],
                column_metrics=[],
            )
        ],
        metric_packages=["pkg1"],
    )
    c2 = RootConfig(
        data_sources=[
            DataSourceDefinition(name="d1", files=[FileSource(alias="f2", path="p2")]),
            DataSourceDefinition(name="d2", files=[]),
        ],
        analysis_tasks=[
            AnalysisTask(
                name="e2",
                data_source_name="d2",
                scope="column_global",
                default_metrics=[],
                column_metrics=[],
            )
        ],
        metric_packages=["pkg2", "pkg1"],
    )
    merged = RootConfig.merge(c1, c2)
    assert len(merged.data_sources) == 2
    ds_map = {ds.name: ds for ds in merged.data_sources}
    assert ds_map["d1"].files[0].alias == "f2"
    assert "d2" in ds_map
    assert len(merged.analysis_tasks) == 2
    task_names = {task.name for task in merged.analysis_tasks}
    assert "e1" in task_names
    assert "e2" in task_names
    assert sorted(merged.metric_packages) == sorted(["pkg1", "pkg2"])


def test_rootconfig_aliases_in_yaml_parsing(tmp_path):
    yaml_content_old_names = """
datasets:
  - name: ds_from_yaml
    files: [{alias: f_yaml, path: data.csv}]
estimators:
  - name: est_from_yaml
    dataset: ds_from_yaml
    view: column_global
    default_metrics: [m1]
metric_packages: [pkg_yaml]
"""
    cfg_path = tmp_path / "test_aliases.yaml"
    cfg_path.write_text(yaml_content_old_names)

    # FIX: Use yaml.safe_load and RootConfig.model_validate directly
    with open(cfg_path) as f:
        yaml_data = yaml.safe_load(f)

    assert yaml_data is not None, "YAML data should not be None"
    loaded_cfg = RootConfig.model_validate(yaml_data)

    assert loaded_cfg.data_sources[0].name == "ds_from_yaml"
    assert loaded_cfg.analysis_tasks[0].name == "est_from_yaml"
    assert loaded_cfg.analysis_tasks[0].data_source_name == "ds_from_yaml"
    assert loaded_cfg.analysis_tasks[0].scope == "column_global"
    assert loaded_cfg.metric_packages == ["pkg_yaml"]


# --- ValidatorConfig Tests (11.8.4) ---


class TestValidatorConfig:
    """Tests for ValidatorConfig model."""

    def test_basic_construction(self) -> None:
        """ValidatorConfig can be constructed with type and params."""
        config = ValidatorConfig(type="min", params={"min_value": 0})
        assert config.type == "min"
        assert config.params == {"min_value": 0}

    def test_create_validator(self) -> None:
        """ValidatorConfig.create_validator() returns a Validator."""
        config = ValidatorConfig(type="max", params={"max_value": 100})
        validator = config.create_validator()
        assert validator.name == "max"

    def test_create_validator_with_range(self) -> None:
        """ValidatorConfig works with range validator."""
        config = ValidatorConfig(
            type="range", params={"min_value": 10, "max_value": 100}
        )
        validator = config.create_validator()
        assert validator.name == "range"

    def test_unknown_validator_raises(self) -> None:
        """Unknown validator type raises KeyError."""
        config = ValidatorConfig(type="unknown_validator")
        with pytest.raises(KeyError):
            config.create_validator()


class TestAnalysisTaskValidators:
    """Tests for AnalysisTask validator integration (11.8.4)."""

    def test_validators_field(self) -> None:
        """AnalysisTask accepts validators field."""
        task = AnalysisTask(
            name="test",
            data_source_name="ds1",
            scope="table",
            validators={
                "count": ValidatorConfig(type="min", params={"min_value": 100})
            },
        )
        assert task.validators is not None
        assert "count" in task.validators

    def test_column_validators_field(self) -> None:
        """AnalysisTask accepts column_validators field."""
        task = AnalysisTask(
            name="test",
            data_source_name="ds1",
            scope="table",
            column_validators={
                "email": {
                    "null_count": ValidatorConfig(type="max", params={"max_value": 0})
                }
            },
        )
        assert task.column_validators is not None
        assert "email" in task.column_validators

    def test_get_effective_validators_thresholds_only(self) -> None:
        """get_effective_validators converts thresholds to validators."""
        task = AnalysisTask(
            name="test",
            data_source_name="ds1",
            scope="table",
            thresholds={
                "null_count": ThresholdRule(max=0.05),
                "row_count": ThresholdRule(min=1000),
            },
        )
        global_v, col_v = task.get_effective_validators()
        assert "null_count" in global_v
        assert "row_count" in global_v
        assert global_v["null_count"].name == "threshold"

    def test_get_effective_validators_validators_only(self) -> None:
        """get_effective_validators works with validators only."""
        task = AnalysisTask(
            name="test",
            data_source_name="ds1",
            scope="table",
            validators={
                "distinct_count": ValidatorConfig(
                    type="range", params={"min_value": 10, "max_value": 1000}
                )
            },
        )
        global_v, col_v = task.get_effective_validators()
        assert "distinct_count" in global_v
        assert global_v["distinct_count"].name == "range"

    def test_get_effective_validators_mixed(self) -> None:
        """get_effective_validators merges thresholds and validators."""
        task = AnalysisTask(
            name="test",
            data_source_name="ds1",
            scope="table",
            thresholds={
                "null_count": ThresholdRule(max=0.05),
            },
            validators={
                "distinct_count": ValidatorConfig(type="min", params={"min_value": 10})
            },
        )
        global_v, col_v = task.get_effective_validators()
        assert "null_count" in global_v
        assert "distinct_count" in global_v

    def test_validators_override_thresholds(self) -> None:
        """Explicit validators override threshold-derived validators."""
        task = AnalysisTask(
            name="test",
            data_source_name="ds1",
            scope="table",
            thresholds={
                "count": ThresholdRule(min=100),  # Threshold
            },
            validators={
                "count": ValidatorConfig(
                    type="equals", params={"expected": 50}
                )  # Overrides
            },
        )
        global_v, col_v = task.get_effective_validators()
        # Validator should override threshold
        assert global_v["count"].name == "equals"

    def test_column_validators_from_thresholds(self) -> None:
        """Column thresholds are converted to column validators."""
        task = AnalysisTask(
            name="test",
            data_source_name="ds1",
            scope="table",
            column_thresholds={"email": {"null_count": ThresholdRule(max=0.0)}},
        )
        global_v, col_v = task.get_effective_validators()
        assert "email" in col_v
        assert "null_count" in col_v["email"]
        assert col_v["email"]["null_count"].name == "threshold"

    def test_column_validators_override_column_thresholds(self) -> None:
        """Explicit column validators override column threshold-derived validators."""
        task = AnalysisTask(
            name="test",
            data_source_name="ds1",
            scope="table",
            column_thresholds={"email": {"null_count": ThresholdRule(max=0.05)}},
            column_validators={
                "email": {
                    "null_count": ValidatorConfig(type="equals", params={"expected": 0})
                }
            },
        )
        global_v, col_v = task.get_effective_validators()
        # Explicit column validator should override
        assert col_v["email"]["null_count"].name == "equals"

    def test_empty_task_returns_empty_validators(self) -> None:
        """Task with no thresholds or validators returns empty dicts."""
        task = AnalysisTask(
            name="test",
            data_source_name="ds1",
            scope="table",
        )
        global_v, col_v = task.get_effective_validators()
        assert global_v == {}
        assert col_v == {}
