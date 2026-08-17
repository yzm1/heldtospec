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
    assert col2.unique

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
    df = generator.generate()["ds1"]

    assert df.height == 10
    # Check pattern
    import re

    pattern = re.compile("^[A-Z]{3}$")
    for val in df["code"]:
        assert pattern.match(val)


# --- Added by the generate/generators.py audit ------------------------------
#
# Every column generator was handed `spec.seed` unchanged, so two columns of
# the same type and range produced byte-identical data:
#
#     ┌─────┬─────┬─────┐
#     │ a   ┆ b   ┆ id  │
#     ╞═════╪═════╪═════╡
#     │ 90  ┆ 90  ┆ 86  │
#     │ 774 ┆ 774 ┆ 695 │
#     │ 655 ┆ 655 ┆ 976 │
#     └─────┴─────┴─────┘
#
# For synthetic test data that is close to useless: a generated dataset is
# usually there to exercise correlation, joins, cross-column uniqueness or
# drift, and every same-typed pair came out perfectly correlated.


def _table(seed, names=("a", "b", "c"), rows=5):
    from quivra.generate.generators import DataGenerator
    from quivra.generate.models import (
        ColumnSpec,
        DataType,
        GenerationPlan,
        TableSpec,
    )

    spec = TableSpec(
        name="t",
        row_count=rows,
        seed=seed,
        columns=[
            ColumnSpec(
                name=n, data_type=DataType.INTEGER, min_value=1, max_value=10_000
            )
            for n in names
        ],
    )
    return DataGenerator(GenerationPlan(tables=[spec])).generate()["t"]


class TestColumnsAreIndependent:
    def test_two_columns_of_the_same_type_differ(self):
        df = _table(42)
        assert df["a"].to_list() != df["b"].to_list()
        assert df["b"].to_list() != df["c"].to_list()

    def test_the_same_seed_still_reproduces_the_data(self):
        """Independence must not cost reproducibility."""
        assert _table(42)["a"].to_list() == _table(42)["a"].to_list()

    def test_a_different_seed_produces_different_data(self):
        assert _table(42)["a"].to_list() != _table(99)["a"].to_list()

    def test_reordering_columns_does_not_change_their_data(self):
        """The per-column seed derives from the name, not the position."""
        forward = _table(42, names=("a", "b", "c"))
        reversed_ = _table(42, names=("c", "b", "a"))
        assert forward["a"].to_list() == reversed_["a"].to_list()
        assert forward["c"].to_list() == reversed_["c"].to_list()

    def test_an_unseeded_table_still_generates(self):
        df = _table(None)
        assert df.height == 5

    def test_the_derivation_does_not_use_pythons_randomised_hash(self):
        """`hash()` on a string varies per process, which would trade a
        correlation bug for a reproducibility one."""
        import os
        import subprocess
        import sys

        script = (
            "from quivra.generate.generators import DataGenerator\n"
            "from quivra.generate.models import ColumnSpec, DataType, GenerationPlan, TableSpec\n"
            "spec = TableSpec(name='t', row_count=4, seed=42, columns=["
            "ColumnSpec(name='a', data_type=DataType.INTEGER, min_value=1, max_value=10000)])\n"
            "df = DataGenerator(GenerationPlan(tables=[spec])).generate()['t']\n"
            "print(','.join(str(v) for v in df['a'].to_list()))\n"
        )
        outputs = set()
        for hashseed in ("0", "1", "12345"):
            result = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                env={**os.environ, "PYTHONHASHSEED": hashseed},
                timeout=180,
            )
            assert result.returncode == 0, result.stderr[-400:]
            outputs.add(result.stdout.strip().splitlines()[-1])
        assert len(outputs) == 1, f"data varied with PYTHONHASHSEED: {outputs}"
