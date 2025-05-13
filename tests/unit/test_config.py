# tests/unit/test_config.py
import pytest
from pydantic import ValidationError

from quivra.config import (
    AnalysisTask,
    BaseStrategyOptions,  # Not used directly in this file, but good for context
    ColumnMetricRule,
    DataSourceDefinition,
    FileSource,
    JoinRule,
    RootConfig,
)


# --- AnalysisTask Validation ---
def test_analysistask_basic_structure_with_aliases():
    # Corrected: Use actual field names for instantiation
    task = AnalysisTask(
        name="task1",
        data_source_name="ds1",  # Was 'dataset'
        data_view_strategy="column_global",  # Was 'view'
        strategy_options={},
        default_metrics=["metric1"],
    )
    assert task.name == "task1"
    assert task.data_source_name == "ds1"
    assert task.data_view_strategy == "column_global"


def test_analysistask_basic_structure_direct_names():
    task = AnalysisTask(
        name="task_direct",
        data_source_name="ds_direct",
        data_view_strategy="slice_aggregate",
        strategy_options={"column_range": "a,b"},
        default_metrics=["metric2"],
    )
    assert task.data_source_name == "ds_direct"
    assert task.data_view_strategy == "slice_aggregate"


def test_analysistask_with_strategy_options():
    task = AnalysisTask(
        name="task_grouped",
        data_source_name="ds1",
        data_view_strategy="grouped_column_iterative",
        strategy_options={"id_col": "user_id", "order_col": "timestamp"},
        default_metrics=["metric1"],
    )
    assert task.strategy_options["id_col"] == "user_id"


def test_analysistask_invalid_view_name():
    with pytest.raises(ValidationError) as excinfo:
        AnalysisTask(
            name="task_invalid_view",
            data_source_name="ds1",
            data_view_strategy="non_existent_view_strategy",  # This will fail Literal check # type: ignore
            strategy_options={},
            default_metrics=[],
            column_metrics=[],
        )
    # Check that the error message contains information about the invalid value and field
    error_str = str(excinfo.value)
    assert "data_view_strategy" in error_str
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
    assert fs.row_query == "new_a > 10"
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
                data_view_strategy="column_global",
                default_metrics=[],
                column_metrics=[],
            )
        ],
        metric_packages=["pkg1"],
    )
    c2 = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="d1", files=[FileSource(alias="f2", path="p2")]
            ),  # Overrides d1
            DataSourceDefinition(name="d2", files=[]),
        ],
        analysis_tasks=[
            AnalysisTask(
                name="e2",
                data_source_name="d2",
                data_view_strategy="column_global",
                default_metrics=[],
                column_metrics=[],
            )
        ],
        metric_packages=["pkg2", "pkg1"],  # pkg1 is duplicate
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

    from quivra.cli import load_configs_from_paths

    loaded_cfg = load_configs_from_paths([cfg_path])
    assert loaded_cfg.data_sources[0].name == "ds_from_yaml"
    assert loaded_cfg.analysis_tasks[0].name == "est_from_yaml"
    assert loaded_cfg.analysis_tasks[0].data_source_name == "ds_from_yaml"
    assert loaded_cfg.analysis_tasks[0].data_view_strategy == "column_global"
    assert loaded_cfg.metric_packages == ["pkg_yaml"]
