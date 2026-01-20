import polars as pl
import pytest

from quivra.config.models import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    RootConfig,
    ThresholdRule,
)
from quivra.generate.generators import DataGenerator
from quivra.generate.models import DataType
from quivra.generate.planner import GenerationPlanner


def test_generate_basic():
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1",
                files=[FileSource(alias="f1", path="data.csv", cols=["col1", "col2"])],
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="check1",
                dataset="ds1",
                scope="each_column",
                columns={"col1": ["min", "max"], "col2": ["unique"]},
                column_thresholds={
                    "col1": {
                        "min": ThresholdRule(min=10),
                        "max": ThresholdRule(max=100),
                    }
                },
            )
        ],
    )

    planner = GenerationPlanner(config)
    plan = planner.plan({"ds1": 50}, seed=42)

    assert len(plan.tables) == 1
    table = plan.tables[0]
    assert table.name == "ds1"
    assert table.row_count == 50
    assert len(table.columns) == 2

    col1 = next(c for c in table.columns if c.name == "col1")
    assert col1.min_value == 10.0
    assert col1.max_value == 100.0
    assert col1.data_type == DataType.FLOAT

    col2 = next(c for c in table.columns if c.name == "col2")
    assert col2.unique == True

    generator = DataGenerator(plan)
    dfs = generator.generate()

    assert "ds1" in dfs
    df = dfs["ds1"]
    assert df.height == 50
    assert "col1" in df.columns
    assert "col2" in df.columns

    # Verify constraints
    assert df["col1"].min() >= 10
    assert df["col1"].max() <= 100
    assert df["col2"].n_unique() == 50


def test_generate_regex():
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1",
                files=[FileSource(alias="f1", path="data.csv", cols=["code"])],
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="check_regex",
                dataset="ds1",
                scope="each_column",
                columns={
                    "code": [
                        {"name": "regex_match", "parameters": {"pattern": "^[A-Z]{3}$"}}
                    ]
                },
            )
        ],
    )

    planner = GenerationPlanner(config)
    plan = planner.plan({"ds1": 10}, seed=42)

    generator = DataGenerator(plan)
    df = dfs = generator.generate()["ds1"]

    assert df.height == 10
    # Check pattern
    import re

    pattern = re.compile("^[A-Z]{3}$")
    for val in df["code"]:
        assert pattern.match(val)
