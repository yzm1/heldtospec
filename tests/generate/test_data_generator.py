import pytest

from heldtospec.config.models import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    RootConfig,
    ThresholdRule,
)
from heldtospec.generate.generators import DataGenerator
from heldtospec.generate.models import DataType
from heldtospec.generate.planner import GenerationPlanner


# NOTE: this used the metric names "min", "max" and "unique". None of them
# exists - the validator rejects such a config with "references unknown metric
# 'min'" - so the fixture described a config that could never occur, and passed
# only because the planner matched the same fictional names.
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
                columns={
                    "col1": ["column_min", "column_max"],
                    "col2": ["column_uniqueness_percentage"],
                },
                column_thresholds={
                    "col1": {
                        "column_min": ThresholdRule(min=10),
                        "column_max": ThresholdRule(max=100),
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
    from heldtospec.generate.generators import DataGenerator
    from heldtospec.generate.models import (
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
            "from heldtospec.generate.generators import DataGenerator\n"
            "from heldtospec.generate.models import ColumnSpec, DataType, GenerationPlan, TableSpec\n"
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


# --- Added by the generate/models.py audit ----------------------------------
#
# `nullable` and `null_probability` are declared on ColumnSpec and were read by
# no strategy at all - `grep -rn "null_probability" strategies/` found nothing:
#
#     integer   nullable=True null_probability=0.5 -> nulls: 0/20
#     string    nullable=True null_probability=0.5 -> nulls: 0/20
#     boolean   nullable=True null_probability=0.5 -> nulls: 0/20
#     date      nullable=True null_probability=0.5 -> nulls: 0/20
#
# Exercising null handling is one of the main reasons to generate test data, so
# the setting quietly doing nothing meant those tests passed against data that
# could not fail them.


def _column(data_type, rows=200, seed=3, **kw):
    from heldtospec.generate.generators import DataGenerator
    from heldtospec.generate.models import (
        ColumnSpec,
        GenerationPlan,
        TableSpec,
    )

    spec = TableSpec(
        name="t",
        row_count=rows,
        seed=seed,
        columns=[ColumnSpec(name="v", data_type=data_type, **kw)],
    )
    return DataGenerator(GenerationPlan(tables=[spec])).generate()["t"]["v"]


class TestNullsAreActuallyGenerated:
    @pytest.mark.parametrize(
        "data_type,extra",
        [
            ("integer", {"min_value": 1, "max_value": 10}),
            ("string", {}),
            ("boolean", {}),
            ("date", {}),
        ],
    )
    def test_a_nullable_column_gets_nulls(self, data_type, extra):
        from heldtospec.generate.models import DataType

        series = _column(
            DataType(data_type), nullable=True, null_probability=0.5, **extra
        )
        assert series.null_count() > 0, f"{data_type}: asked for 50% nulls, got none"

    def test_the_proportion_is_roughly_right(self):
        from heldtospec.generate.models import DataType

        series = _column(
            DataType.INTEGER,
            nullable=True,
            null_probability=0.5,
            min_value=1,
            max_value=10,
        )
        assert 0.3 < series.null_count() / len(series) < 0.7

    def test_a_column_that_is_not_nullable_gets_none(self):
        from heldtospec.generate.models import DataType

        series = _column(
            DataType.INTEGER, null_probability=0.5, min_value=1, max_value=10
        )
        assert series.null_count() == 0

    def test_zero_probability_gets_none(self):
        from heldtospec.generate.models import DataType

        series = _column(DataType.INTEGER, nullable=True, min_value=1, max_value=10)
        assert series.null_count() == 0

    def test_nulls_are_reproducible(self):
        from heldtospec.generate.models import DataType

        kw = dict(nullable=True, null_probability=0.3, min_value=1, max_value=99)
        assert (
            _column(DataType.INTEGER, **kw).to_list()
            == _column(DataType.INTEGER, **kw).to_list()
        )

    def test_a_unique_column_is_left_alone(self, caplog):
        """Nulls would defeat the uniqueness the column asked for."""
        from heldtospec.generate.models import DataType

        with caplog.at_level("WARNING"):
            series = _column(
                DataType.INTEGER,
                rows=20,
                nullable=True,
                null_probability=0.5,
                unique=True,
                min_value=1,
                max_value=10_000,
            )
        assert series.null_count() == 0
        assert "unique and nullable" in caplog.text


class TestSpecBoundsAreEnforced:
    @pytest.mark.parametrize("bad", [5, -1])
    def test_null_probability_must_be_a_probability(self, bad):
        """`null_probability: 5` is the natural way to write "5%"."""
        from pydantic import ValidationError

        from heldtospec.generate.models import ColumnSpec, DataType

        with pytest.raises(ValidationError):
            ColumnSpec(name="v", data_type=DataType.INTEGER, null_probability=bad)

    def test_a_mistyped_field_is_rejected(self):
        from pydantic import ValidationError

        from heldtospec.generate.models import ColumnSpec, DataType

        with pytest.raises(ValidationError, match="nulable"):
            ColumnSpec(name="v", data_type=DataType.INTEGER, nulable=True)

    def test_negative_row_count_is_rejected(self):
        from pydantic import ValidationError

        from heldtospec.generate.models import TableSpec

        with pytest.raises(ValidationError):
            TableSpec(name="t", row_count=-5, columns=[])
