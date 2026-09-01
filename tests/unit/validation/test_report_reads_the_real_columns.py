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

from lydite.config.models import RootConfig
from lydite.errors import ExitCode
from lydite.validation.converter import convert_to_report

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
    import lydite
    from lydite.output.processing import results_to_dataframe

    assert lydite  # imported for the side effect of registering builtins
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
