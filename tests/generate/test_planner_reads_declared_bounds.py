"""`quivra generate` must honour what `quivra infer` writes.

`infer` describes a numeric column with `range_check` (`parameters: min, max`)
and pins its type with `schema_match`'s `expected_schema`. The planner read
neither: it handled only `value_range` - a metric that registers no parameters
at all - and guessed the column type from which metric *names* were attached.
So `generate` emitted random strings for columns declared `Int64`, and the
round-trip `infer -> generate -> validate` could not pass.
"""

import polars as pl

from quivra.config.models import (
    AnalysisTask,
    ColumnMetricRule,
    DataSourceDefinition,
    FileSource,
    ParameterizedMetric,
    RootConfig,
)
from quivra.generate.generators import DataGenerator
from quivra.generate.models import DataType
from quivra.generate.planner import GenerationPlanner


def _config(*tasks: AnalysisTask) -> RootConfig:
    return RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1",
                files=[
                    FileSource(alias="f1", path="data.csv", cols=["id", "amount"])
                ],
            )
        ],
        analysis_tasks=list(tasks),
    )


def _schema_task(schema: dict[str, str]) -> AnalysisTask:
    return AnalysisTask(
        name="inferred_schema_check",
        dataset="ds1",
        scope="table",
        default_metrics=[
            ParameterizedMetric(
                name="schema_match", parameters={"expected_schema": schema}
            )
        ],
        thresholds={"schema_match": {"min": 1.0}},
    )


def _range_task(name: str, col: str, lo: float, hi: float) -> AnalysisTask:
    return AnalysisTask(
        name=name,
        dataset="ds1",
        scope="each_column",
        column_metrics=[
            ColumnMetricRule(
                cols=[col],
                metrics=[
                    ParameterizedMetric(
                        name="range_check", parameters={"min": lo, "max": hi}
                    )
                ],
            )
        ],
    )


def _column(plan, name):
    return next(c for c in plan.tables[0].columns if c.name == name)


def test_range_check_bounds_reach_the_plan():
    plan = GenerationPlanner(
        _config(_range_task("amount_range", "amount", -3.9, 54.9))
    ).plan({"ds1": 10})

    amount = _column(plan, "amount")
    assert amount.min_value == -3.9
    assert amount.max_value == 54.9
    # A bounded numeric column is not a string one.
    assert amount.data_type is not DataType.STRING


def test_declared_schema_pins_the_column_type():
    plan = GenerationPlanner(
        _config(
            _schema_task({"id": "Int64", "amount": "Float64"}),
            _range_task("id_range", "id", -8, 109),
        )
    ).plan({"ds1": 10})

    # `range_check` alone would make `id` a float; the declared schema wins.
    assert _column(plan, "id").data_type is DataType.INTEGER
    assert _column(plan, "amount").data_type is DataType.FLOAT


def test_declared_schema_wins_from_the_columns_mapping_too():
    """The declaration must hold whichever branch mentioned the column.

    `column_metrics` and the `columns` mapping are two ways of saying the same
    thing, so a fix applied to only one of them is not a fix.
    """
    task = AnalysisTask(
        name="id_range",
        dataset="ds1",
        scope="each_column",
        columns={
            "id": [
                ParameterizedMetric(
                    name="range_check", parameters={"min": -8, "max": 109}
                )
            ]
        },
    )
    plan = GenerationPlanner(
        _config(_schema_task({"id": "Int64"}), task)
    ).plan({"ds1": 10})

    assert _column(plan, "id").data_type is DataType.INTEGER
    assert _column(plan, "id").min_value == -8


def test_generated_frame_stays_inside_the_bounds_it_was_given():
    """The round-trip property: what `generate` writes, `validate` accepts."""
    config = _config(
        _schema_task({"id": "Int64", "amount": "Float64"}),
        _range_task("id_range", "id", -8, 109),
        _range_task("amount_range", "amount", -3.9, 54.9),
    )
    plan = GenerationPlanner(config).plan({"ds1": 50})
    frame = DataGenerator(plan).generate()["ds1"]

    assert frame.schema["id"] == pl.Int64
    assert frame.schema["amount"] == pl.Float64
    assert frame["id"].min() >= -8
    assert frame["id"].max() <= 109
    assert frame["amount"].min() >= -3.9
    assert frame["amount"].max() <= 54.9
