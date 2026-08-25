"""Metric input shape is part of planning, not an evaluator guess.

An iterative scope can legitimately host both column metrics and one aggregate
metric per slice.  Before input modes existed, ``windowed`` sent every default
metric through the column loop, so ``row_count`` appeared once per column and
the same failed threshold was counted repeatedly.
"""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from quivra.capabilities import MetricInputMode
from quivra.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from quivra.errors import ConfigError, ExitCode
from quivra.metric_loader import discover_and_load_all_metrics
from quivra.planning import build_execution_plan
from quivra.registry import get_metric_metadata


@pytest.fixture
def window_source(tmp_path):
    path = tmp_path / "windows.parquet"
    pl.DataFrame(
        {
            "ts": [dt.datetime(2024, 1, 1, hour) for hour in (0, 2, 5)],
            "amount": [10.0, None, 30.0],
        }
    ).write_parquet(path)
    return path


def _config(window_source, **task_fields):
    return RootConfig(
        sources=[
            DataSourceDefinition(
                name="events",
                files=[FileSource(alias="main", path=str(window_source))],
            )
        ],
        validate=[
            AnalysisTask(
                name="quality",
                dataset="events",
                scope="windowed",
                scope_options={"timestamp_col": "ts", "window_size": "2h"},
                **task_fields,
            )
        ],
    )


def test_builtin_input_modes_are_explicit():
    discover_and_load_all_metrics()
    assert get_metric_metadata("row_count").input_mode is MetricInputMode.SLICE
    assert (
        get_metric_metadata("column_null_percentage").input_mode
        is MetricInputMode.COLUMN
    )
    assert (
        get_metric_metadata("pearson_r").input_mode is MetricInputMode.PREDICTOR_TARGET
    )


def test_windowed_slice_metric_runs_once_per_window(window_source):
    from quivra.cli import run_pipeline

    result = run_pipeline(
        _config(
            window_source,
            checks=["row_count"],
            thresholds={"row_count": {"min": 5}},
        )
    )

    assert result.exit_code == ExitCode.THRESHOLD_VIOLATION
    assert result.results.height == 3
    assert result.results["window_start"].n_unique() == 3
    assert result.results["column"].to_list() == [None, None, None]
    assert len(result.violations) == 3


def test_windowed_mixed_modes_keep_column_fanout_only_for_column_metrics(
    window_source,
):
    from quivra.cli import run_pipeline

    result = run_pipeline(
        _config(window_source, checks=["row_count", "column_null_percentage"])
    )

    by_metric = result.results.partition_by("metric", as_dict=True)
    row_counts = by_metric[("row_count",)]
    null_rates = by_metric[("column_null_percentage",)]
    assert row_counts.height == 3
    assert row_counts["column"].to_list() == [None, None, None]
    assert null_rates.height == 6
    assert set(null_rates["column"]) == {"ts", "amount"}


def test_planning_rejects_a_column_metric_on_an_aggregate_scope(window_source):
    config = _config(window_source, checks=["column_mean"])
    config.analysis_tasks[0].scope = "table"
    config.analysis_tasks[0].scope_options = {}

    with pytest.raises(ConfigError, match="column input.*aggregate scope 'table'"):
        build_execution_plan(config, degradation_mode="strict")


def test_planning_rejects_a_slice_metric_in_a_column_rule(window_source):
    config = _config(window_source, columns={"amount": ["row_count"]})

    with pytest.raises(ConfigError, match="slice input.*column-specific"):
        build_execution_plan(config, degradation_mode="strict")
