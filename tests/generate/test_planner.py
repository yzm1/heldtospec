from heldtospec.config.models import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    RootConfig,
    ThresholdRule,
)
from heldtospec.generate.models import DataType, DistributionType
from heldtospec.generate.planner import GenerationPlanner

# NOTE: these two fixtures used `"min"` and `"max"` as metric names. Neither is
# a metric heldtospec has - the validator rejects such a config outright with
# "Task 'check_age' references unknown metric 'min'" - so they built configs
# that could never occur, and passed only because the planner matched the same
# fictional names. Updated to the real ones (`column_min`, `column_max`).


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
                columns={"age": ["column_min", "column_max"]},
                column_thresholds={
                    "age": {
                        "column_min": ThresholdRule(min=18),
                        "column_max": ThresholdRule(max=120),
                    }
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
                column_thresholds={"score": {"column_min": ThresholdRule(min=0)}},
            ),
            AnalysisTask(
                name="check_max",
                dataset="ds1",
                scope="each_column",
                column_thresholds={"score": {"column_max": ThresholdRule(max=100)}},
            ),
        ],
    )

    planner = GenerationPlanner(config)
    plan = planner.plan({"ds1": 10})

    col = plan.tables[0].columns[0]
    assert col.name == "score"
    assert col.min_value == 0
    assert col.max_value == 100


# --- Added by the generate/planner.py audit ---------------------------------
#
# The planner matched on metric names that do not exist. `mean`, `std`, `sum`,
# `min`, `max` and `unique` are not metrics heldtospec has - the real names are all
# prefixed (`column_mean`, `column_stddev`, `column_uniqueness_percentage`) -
# so eight of the ten comparisons were dead. A column declared with
# column_mean/column_min/column_max plus numeric thresholds planned as:
#
#     amount   type=string   min=None max=None regex=None
#
# and `heldtospec generate` then produced random strings for it, which failed the
# very config the data was generated from.


def _plan_from(yaml_text: str, tmp_path):
    from heldtospec.cli.config_loader import load_configs_from_paths
    from heldtospec.generate.planner import GenerationPlanner

    cfg_path = tmp_path / "c.yaml"
    cfg_path.write_text(yaml_text, encoding="utf-8")
    config = load_configs_from_paths([cfg_path])
    plan = GenerationPlanner(config).plan({"sales": 5}, seed=1)
    return {c.name: c for t in plan.tables for c in t.columns}


NUMERIC_CONFIG = """sources:
  - name: sales
    files: [{alias: main, path: data.csv, cols: [amount, code, id]}]
validate:
  - name: t
    dataset: sales
    scope: each_column
    columns:
      amount: [column_mean, column_min, column_max]
      code:
        - name: regex_match
          parameters: {pattern: "^[A-Z]{3}$"}
      id: [column_uniqueness_percentage]
    column_thresholds:
      amount:
        column_min: {min: 0}
        column_max: {max: 100}
"""


class TestTheRealMetricNamesAreMatched:
    def test_statistical_metrics_imply_a_numeric_column(self, tmp_path):
        cols = _plan_from(NUMERIC_CONFIG, tmp_path)
        assert cols["amount"].data_type.value == "float"

    def test_thresholds_set_the_bounds(self, tmp_path):
        cols = _plan_from(NUMERIC_CONFIG, tmp_path)
        assert cols["amount"].min_value == 0
        assert cols["amount"].max_value == 100

    def test_a_uniqueness_metric_marks_the_column_unique(self, tmp_path):
        cols = _plan_from(NUMERIC_CONFIG, tmp_path)
        assert cols["id"].unique is True

    def test_regex_still_works(self, tmp_path):
        """One of the two rules that was already correct."""
        cols = _plan_from(NUMERIC_CONFIG, tmp_path)
        assert cols["code"].regex_pattern == "^[A-Z]{3}$"
        assert cols["code"].data_type.value == "string"

    def test_value_range_parameters_set_the_bounds(self, tmp_path):
        """This is the shape contracts/mapper.py emits."""
        cols = _plan_from(
            """sources:
  - name: sales
    files: [{alias: main, path: data.csv, cols: [amount]}]
validate:
  - name: t
    dataset: sales
    scope: each_column
    columns:
      amount:
        - name: value_range
          parameters: {min_value: 0, max_value: 100}
""",
            tmp_path,
        )
        assert cols["amount"].data_type.value == "float"
        assert cols["amount"].min_value == 0
        assert cols["amount"].max_value == 100


class TestTheMetricNameListsCannotDriftSilently:
    """The whole defect was a hardcoded list that stopped matching reality."""

    def test_every_numeric_metric_name_exists(self):
        from heldtospec.generate.planner import NUMERIC_METRICS
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        missing = sorted(NUMERIC_METRICS - set(get_all_metrics()))
        assert not missing, (
            f"NUMERIC_METRICS names no longer in the registry: {missing}"
        )

    def test_every_uniqueness_metric_name_exists(self):
        from heldtospec.generate.planner import UNIQUENESS_METRICS
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        missing = sorted(UNIQUENESS_METRICS - set(get_all_metrics()))
        assert not missing, (
            f"UNIQUENESS_METRICS names no longer in the registry: {missing}"
        )

    def test_the_metric_names_matched_inline_exist_too(self):
        """`regex_match`, `allowed_values`, `value_range` and the two threshold
        keys are matched as literals in the planner body."""
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        known = set(get_all_metrics())
        for name in (
            "regex_match",
            "allowed_values",
            "value_range",
            "column_min",
            "column_max",
        ):
            assert name in known, f"planner matches on '{name}', which does not exist"


def test_generated_data_satisfies_the_config_it_came_from(tmp_path):
    """The round trip: plan -> generate -> validate."""
    import polars as pl

    from heldtospec.cli.config_loader import load_configs_from_paths
    from heldtospec.generate.generators import DataGenerator
    from heldtospec.generate.planner import GenerationPlanner

    cfg_path = tmp_path / "c.yaml"
    cfg_path.write_text(
        """sources:
  - name: sales
    files: [{alias: main, path: sales.csv, cols: [amount]}]
validate:
  - name: t
    dataset: sales
    scope: each_column
    columns:
      amount:
        - name: value_range
          parameters: {min_value: 0, max_value: 100}
    column_thresholds:
      amount: {value_range: {eq: 0}}
""",
        encoding="utf-8",
    )
    config = load_configs_from_paths([cfg_path])
    plan = GenerationPlanner(config).plan({"sales": 30}, seed=42)
    df = DataGenerator(plan).generate()["sales"]

    assert df["amount"].dtype == pl.Float64, (
        f"amount generated as {df['amount'].dtype}, so it cannot satisfy a numeric range"
    )
    assert df["amount"].min() >= 0
    assert df["amount"].max() <= 100


# --- the planner could only ever emit two of seven DataTypes ------------------
#
# `_infer_column_spec` starts every column at STRING and the only upgrade was
# to FLOAT, so `BooleanGenerator` and `TemporalGenerator` were unreachable from
# a config and a column obviously named `created_at` generated as random text:
#
#     id          amount       is_active      created_at
#     str         f64          str            str
#     C9YfZmm3    -749.391305  u0OSEVNnBWE    SrYylcm


class TestTypeInferenceReachesMoreThanTwoTypes:
    def test_a_temporal_metric_implies_a_timestamp_column(self, tmp_path):
        cols = _plan_from(
            """sources:
  - name: events
    files: [{alias: main, path: e.csv, cols: [created_at]}]
validate:
  - name: t
    dataset: events
    scope: each_column
    columns:
      created_at: [future_date_check]
""",
            tmp_path,
        )
        assert cols["created_at"].data_type.value == "datetime"

    def test_date_format_consistency_keeps_the_column_a_string(self, tmp_path):
        """It checks that date *strings* share a format; its own docstring says
        a non-String column is skipped. Planning it as a timestamp would defeat
        the check it belongs to."""
        cols = _plan_from(
            """sources:
  - name: events
    files: [{alias: main, path: e.csv, cols: [day]}]
validate:
  - name: t
    dataset: events
    scope: each_column
    columns:
      day:
        - name: date_format_consistency
          parameters: {format: "%Y-%m-%d"}
""",
            tmp_path,
        )
        assert cols["day"].data_type.value == "string"

    def test_boolean_allowed_values_imply_a_boolean_column(self, tmp_path):
        cols = _plan_from(
            """sources:
  - name: users
    files: [{alias: main, path: u.csv, cols: [is_active]}]
validate:
  - name: t
    dataset: users
    scope: each_column
    columns:
      is_active:
        - name: allowed_values
          parameters: {values: [true, false]}
""",
            tmp_path,
        )
        assert cols["is_active"].data_type.value == "boolean"

    def test_integer_allowed_values_imply_an_integer_column(self, tmp_path):
        cols = _plan_from(
            """sources:
  - name: users
    files: [{alias: main, path: u.csv, cols: [retries]}]
validate:
  - name: t
    dataset: users
    scope: each_column
    columns:
      retries:
        - name: allowed_values
          parameters: {values: [0, 1, 2, 3]}
""",
            tmp_path,
        )
        assert cols["retries"].data_type.value == "integer"

    def test_string_allowed_values_stay_a_string_column(self, tmp_path):
        cols = _plan_from(
            """sources:
  - name: users
    files: [{alias: main, path: u.csv, cols: [status]}]
validate:
  - name: t
    dataset: users
    scope: each_column
    columns:
      status:
        - name: allowed_values
          parameters: {values: [active, closed]}
""",
            tmp_path,
        )
        assert cols["status"].data_type.value == "string"

    def test_every_temporal_metric_name_exists(self):
        """The same drift guard the other two name lists carry."""
        from heldtospec.generate.planner import TEMPORAL_METRICS
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        missing = sorted(TEMPORAL_METRICS - set(get_all_metrics()))
        assert not missing, (
            f"TEMPORAL_METRICS names no longer in the registry: {missing}"
        )


def test_a_unique_column_generates_data_that_is_actually_unique(tmp_path):
    """`test_a_uniqueness_metric_marks_the_column_unique` checked the *plan*.

    Nothing checked the data, and only the numeric strategy read the flag - so
    the plan said `unique=True` and the generated key column had duplicates.
    """
    from heldtospec.cli.config_loader import load_configs_from_paths
    from heldtospec.generate.generators import DataGenerator
    from heldtospec.generate.planner import GenerationPlanner

    cfg_path = tmp_path / "c.yaml"
    cfg_path.write_text(
        """sources:
  - name: sales
    files: [{alias: main, path: sales.csv, cols: [id, code]}]
validate:
  - name: t
    dataset: sales
    scope: each_column
    columns:
      id: [primary_key_valid]
      code:
        - column_uniqueness_percentage
        - name: regex_match
          parameters: {pattern: "^[A-Z]{5}$"}
""",
        encoding="utf-8",
    )
    config = load_configs_from_paths([cfg_path])
    plan = GenerationPlanner(config).plan({"sales": 40}, seed=42)
    df = DataGenerator(plan).generate()["sales"]

    for column in ("id", "code"):
        assert df[column].n_unique() == df.height, (
            f"{column} was planned unique and generated "
            f"{df[column].n_unique()} distinct values over {df.height} rows"
        )


class TestEveryGenerateModelForbidsUnknownFields:
    """The audit entry for `generate/models.py` asserted that `extra="forbid"`
    was set on every model there. That was true, and nothing re-derived it - so
    a model added later without the setting would silently start accepting
    typos, which is the failure `extra="forbid"` exists to prevent.

    Stated as a property rather than a list, following the pattern
    `test_observability_json_formatter.py` uses for `RESERVED_ATTRS`: measure
    the real thing each run instead of pinning a number that ages.
    """

    @staticmethod
    def _models():
        import inspect

        from pydantic import BaseModel

        from heldtospec.generate import models

        return [
            (name, obj)
            for name, obj in vars(models).items()
            if inspect.isclass(obj)
            and issubclass(obj, BaseModel)
            and obj.__module__ == models.__name__
        ]

    def test_there_is_at_least_one_model_to_check(self):
        """Guards against the property passing vacuously."""
        assert self._models()

    def test_none_of_them_accept_unknown_fields(self):
        lax = [
            name
            for name, obj in self._models()
            if obj.model_config.get("extra") != "forbid"
        ]
        assert not lax, f"models in generate/models.py accepting unknown fields: {lax}"

    def test_a_typo_is_actually_rejected(self):
        """The property, exercised: `extra="forbid"` must reject, not warn."""
        import pytest as _pytest
        from pydantic import ValidationError

        from heldtospec.generate.models import ColumnSpec, DataType

        with _pytest.raises(ValidationError):
            ColumnSpec(name="c", data_type=DataType.STRING, nulable=True)
