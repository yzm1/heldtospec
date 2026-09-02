"""The structured report must read the columns the results frame actually has.

`convert_to_report` asked for `row.get("source")` and
`row.get("execution_time_ms")`. Neither column has ever existed: the results
frame carries `task_name, dataset, metric, column, value, scope,
column_range_applied, duration_ms`. Both lookups returned None and both fell
back to a default, silently.

The consequences reached every structured output:

  - every metric was attributed to a source called "unknown"
  - every duration was 0

JUnit is what CI systems ingest, so this meant `<testsuite name="unknown">`
and `classname="unknown.<metric>"` for every result, collapsing separate
datasets into one meaningless group, with `time="0.000"` throughout -- while
`--format json` of the same run showed the real dataset and real timings.

`.get(name, default)` is what hid it: a typo'd key is indistinguishable from
an absent value, and the report stayed well-formed either way.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.config.models import RootConfig
from heldtospec.errors import ExitCode
from heldtospec.validation.converter import convert_to_report

#: The columns `results_to_dataframe` actually produces.
RESULT_COLUMNS = [
    "task_name",
    "dataset",
    "metric",
    "column",
    "value",
    "scope",
    "column_range_applied",
    "duration_ms",
]


def _frame(rows: list[dict]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema_overrides={"column": pl.String})


@pytest.fixture
def report():
    frame = _frame(
        [
            {
                "task_name": "t1",
                "dataset": "orders",
                "metric": "row_count",
                "column": None,
                "value": 42,
                "scope": "table",
                "column_range_applied": None,
                "duration_ms": 12.5,
            },
            {
                "task_name": "t2",
                "dataset": "customers",
                "metric": "row_count",
                "column": None,
                "value": 7,
                "scope": "table",
                "column_range_applied": None,
                "duration_ms": 3.5,
            },
        ]
    )
    return convert_to_report(frame, [], ExitCode.SUCCESS, RootConfig())


def test_the_dataset_name_survives_into_the_report(report):
    assert [m.source for m in report.metrics] == ["orders", "customers"]
    assert "unknown" not in {m.source for m in report.metrics}


def test_durations_survive_into_the_report(report):
    assert [m.duration_ms for m in report.metrics] == [12.5, 3.5]
    assert report.summary.duration_seconds == pytest.approx(0.016)


def test_the_frame_really_has_these_columns_and_not_the_old_ones():
    """The premise, asserted rather than described.

    If the results frame ever grows a `source` or `execution_time_ms` column,
    the comments explaining this fix become wrong and this is what says so.
    """
    import heldtospec
    from heldtospec.output.processing import results_to_dataframe

    assert heldtospec  # imported for the side effect of registering builtins
    frame = results_to_dataframe(
        [
            {
                "task_name": "t",
                "dataset": "s",
                "metric": "row_count",
                "column": None,
                "value": 1,
                "scope": "table",
                "duration_ms": 1.0,
            }
        ]
    )
    assert "dataset" in frame.columns, frame.columns
    assert "source" not in frame.columns, (
        "a `source` column now exists; revisit converter.py"
    )
    assert "execution_time_ms" not in frame.columns, (
        "an `execution_time_ms` column now exists; revisit converter.py"
    )


def test_a_missing_dataset_still_falls_back(report):
    """The fallback is right for a genuinely absent value; it was only wrong
    as a permanent answer."""
    frame = _frame(
        [
            {
                "task_name": "t",
                "dataset": None,
                "metric": "row_count",
                "column": None,
                "value": 1,
                "scope": "table",
                "column_range_applied": None,
                "duration_ms": 1.0,
            }
        ]
    )
    built = convert_to_report(frame, [], ExitCode.SUCCESS, RootConfig())
    assert built.metrics[0].source == "unknown"


def test_the_sources_the_run_covered_are_listed(report):
    """`ConfigValidationReport.sources` was never populated by anything.

    Every structured report carried `sources: []` however many sources the run
    read, and `SourceValidationInfo` -- exported in
    `heldtospec.validation.__all__` -- was a public type no code path ever
    constructed.
    """
    assert [s.name for s in report.sources] == ["orders", "customers"]


def test_source_paths_come_from_the_config():
    import yaml

    config = RootConfig.model_validate(
        yaml.safe_load(
            """
sources:
  - name: orders
    files: [{alias: a, path: data/o1.csv}, {alias: b, path: data/o2.csv}]
  - name: unused
    files: [{alias: c, path: data/never.csv}]
validate: [{name: t, dataset: orders, scope: table, checks: [row_count]}]
"""
        )
    )
    frame = _frame(
        [
            {
                "task_name": "t",
                "dataset": "orders",
                "metric": "row_count",
                "column": None,
                "value": 1,
                "scope": "table",
                "column_range_applied": None,
                "duration_ms": 1.0,
            }
        ]
    )
    built = convert_to_report(frame, [], ExitCode.SUCCESS, config)

    assert [s.name for s in built.sources] == ["orders"], (
        "a source no task used must not be reported as covered"
    )
    assert built.sources[0].path == "data/o1.csv, data/o2.csv", (
        "a source assembled from several files should name all of them"
    )


def test_a_source_is_listed_once_however_many_metrics_it_produced():
    frame = _frame(
        [
            {
                "task_name": "t",
                "dataset": "orders",
                "metric": name,
                "column": None,
                "value": 1,
                "scope": "table",
                "column_range_applied": None,
                "duration_ms": 1.0,
            }
            for name in ("row_count", "column_mean", "column_max")
        ]
    )
    built = convert_to_report(frame, [], ExitCode.SUCCESS, RootConfig())
    assert [s.name for s in built.sources] == ["orders"]


def test_the_optional_statistics_are_left_unset():
    """Absent is honest; invented numbers would not be."""
    frame = _frame(
        [
            {
                "task_name": "t",
                "dataset": "orders",
                "metric": "row_count",
                "column": None,
                "value": 1,
                "scope": "table",
                "column_range_applied": None,
                "duration_ms": 1.0,
            }
        ]
    )
    source = convert_to_report(frame, [], ExitCode.SUCCESS, RootConfig()).sources[0]
    assert source.row_count is None
    assert source.column_count is None
    assert source.schema is None
