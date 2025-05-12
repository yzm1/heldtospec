# tests/unit/test_config.py
import pytest
from pydantic import ValidationError

from quivra.config import (
    AnalysisTask,
    BaseStrategyOptions,
    ColumnMetricRule,
    DataSourceDefinition,
    FileSource,
    JoinRule,
    RootConfig,
)


# --- AnalysisTask Validation ---
def test_analysistask_basic_structure_with_aliases():
    task = AnalysisTask(
        name="task1",
        dataset="ds1",
        view="column_global",
        strategy_options={},
        default_metrics=["metric1"],
    )
    assert task.name == "task1"
    assert task.data_source_name == "ds1"
    assert task.data_view_strategy == "column_global"


def test_analysistask_basic_structure_direct_names():
    task = AnalysisTask(
        name="task_direct",
        data_source_name="ds_direct",  # Direct name
        data_view_strategy="slice_aggregate",  # Direct name
        strategy_options={"column_range": "a,b"},
        default_metrics=["metric2"],
    )
    assert task.data_source_name == "ds_direct"
    assert task.data_view_strategy == "slice_aggregate"


def test_analysistask_with_strategy_options():
    task = AnalysisTask(
        name="task_grouped",
        data_source_name="ds1",  # Using direct name
        data_view_strategy="grouped_column_iterative",  # Using direct name
        strategy_options={"id_col": "user_id", "order_col": "timestamp"},
        default_metrics=["metric1"],
    )
    assert task.strategy_options["id_col"] == "user_id"


def test_analysistask_invalid_view_name():
    with pytest.raises(ValidationError) as excinfo:
        AnalysisTask(
            name="task_invalid_view",
            data_source_name="ds1",
            data_view_strategy="non_existent_view_strategy",  # This will fail Literal check
            strategy_options={},
        )
    # Check that the error message contains information about the invalid value and field
    assert "data_view_strategy" in str(excinfo.value)
    assert "Input tag 'non_existent_view_strategy' found an error" in str(
        excinfo.value
    ) or "unexpected value; permitted: 'column_global'" in str(
        excinfo.value
    )  # Pydantic v2 error format


# --- FileSource Tests ---
def test_filesource_basic():
    fs = FileSource(alias="f1", path="data/file.csv")
    assert fs.alias == "f1"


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


# --- DataSourceDefinition Tests ---
def test_datasourcedefinition_basic():
    ds_def = DataSourceDefinition(
        name="my_data", files=[FileSource(alias="f", path="p.csv")]
    )
    assert ds_def.name == "my_data"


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


# --- RootConfig Merge ---
def test_rootconfig_merge():
    c1 = RootConfig(
        data_sources=[
            DataSourceDefinition(name="d1", files=[FileSource(alias="f1", path="p1")])
        ],
        analysis_tasks=[
            AnalysisTask(
                name="e1", data_source_name="d1", data_view_strategy="column_global"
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
                name="e2", data_source_name="d2", data_view_strategy="column_global"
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
