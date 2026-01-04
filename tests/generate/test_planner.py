import pytest

from quivra.config.models import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    RootConfig,
    ThresholdRule,
)
from quivra.generate.models import DataType, DistributionType
from quivra.generate.planner import GenerationPlanner


def test_planner_infer_numeric_constraints():
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1",
                files=[FileSource(alias="f1", path="data.csv", cols=["age"])],
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="check_age",
                dataset="ds1",
                scope="each_column",
                columns={"age": ["min", "max"]},
                column_thresholds={
                    "age": {"min": ThresholdRule(min=18), "max": ThresholdRule(max=120)}
                },
            )
        ],
    )

    planner = GenerationPlanner(config)
    plan = planner.plan({"ds1": 10})

    col = plan.tables[0].columns[0]
    assert col.name == "age"
    assert col.min_value == 18
    assert col.max_value == 120
    # Should infer float/numeric because of min/max metrics
    assert col.data_type == DataType.FLOAT


def test_planner_infer_categorical():
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1",
                files=[FileSource(alias="f1", path="data.csv", cols=["status"])],
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="check_status",
                dataset="ds1",
                scope="each_column",
                columns={
                    "status": [
                        {
                            "name": "allowed_values",
                            "parameters": {"values": ["active", "inactive"]},
                        }
                    ]
                },
            )
        ],
    )

    planner = GenerationPlanner(config)
    plan = planner.plan({"ds1": 10})

    col = plan.tables[0].columns[0]
    assert col.name == "status"
    assert col.distribution == DistributionType.CATEGORICAL
    assert set(col.allowed_values) == {"active", "inactive"}
    assert col.data_type == DataType.STRING


def test_planner_infer_regex():
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1", files=[FileSource(alias="f1", path="data.csv", cols=["id"])]
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="check_id",
                dataset="ds1",
                scope="each_column",
                columns={
                    "id": [
                        {"name": "regex_match", "parameters": {"pattern": "^ID-\\d+$"}}
                    ]
                },
            )
        ],
    )

    planner = GenerationPlanner(config)
    plan = planner.plan({"ds1": 10})

    col = plan.tables[0].columns[0]
    assert col.name == "id"
    assert col.regex_pattern == "^ID-\\d+$"
    assert col.data_type == DataType.STRING


def test_planner_multiple_tasks_merge():
    # Test that constraints from multiple tasks are merged
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1",
                files=[FileSource(alias="f1", path="data.csv", cols=["score"])],
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="check_min",
                dataset="ds1",
                scope="each_column",
                column_thresholds={"score": {"min": ThresholdRule(min=0)}},
            ),
            AnalysisTask(
                name="check_max",
                dataset="ds1",
                scope="each_column",
                column_thresholds={"score": {"max": ThresholdRule(max=100)}},
            ),
        ],
    )

    planner = GenerationPlanner(config)
    plan = planner.plan({"ds1": 10})

    col = plan.tables[0].columns[0]
    assert col.name == "score"
    assert col.min_value == 0
    assert col.max_value == 100
