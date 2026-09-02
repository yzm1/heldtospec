"""Metric input shape is part of planning, not an evaluator guess.

An iterative scope can legitimately host both column metrics and one aggregate
metric per slice.  Before input modes existed, ``windowed`` sent every default
metric through the column loop, so ``row_count`` appeared once per column and
the same failed threshold was counted repeatedly.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import polars as pl
import pytest

from heldtospec.capabilities import MetricInputMode
from heldtospec.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from heldtospec.errors import ConfigError, ExitCode
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.planning import build_execution_plan
from heldtospec.registry import get_metric_metadata, register

REPO_ROOT = Path(__file__).resolve().parents[2]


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


def test_registration_rejects_an_unknown_input_mode():
    with pytest.raises(ConfigError, match="input_mode must be one of"):

        @register(input_mode="row")
        def impossible_mode(frame):
            return frame


@pytest.mark.parametrize(
    ("package", "expected"),
    [
        (
            "heldtospec_stats",
            {"ks_test": "slice", "population_stability_index": "slice"},
        ),
        ("heldtospec_ml", {"linreg_r2": "predictor_target"}),
        (
            "heldtospec_llm",
            {
                "reasoning_quality_assessment_llm": "column",
                "reasoning_consistency_heuristic": "slice",
            },
        ),
    ],
)
def test_optional_package_metrics_declare_their_input_modes(package, expected):
    package_source = REPO_ROOT / "packages" / package.replace("_", "-") / "src"
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        [str(package_source), environment.get("PYTHONPATH", "")]
    )
    code = f"""
import json
import heldtospec.metrics
import {package}
from heldtospec.registry import get_metric_metadata
expected = {expected!r}
print('__INPUT_MODES__' + json.dumps({{
    name: get_metric_metadata(name).input_mode.value for name in expected
}}))
"""

    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    payload = next(
        line.removeprefix("__INPUT_MODES__")
        for line in completed.stdout.splitlines()
        if line.startswith("__INPUT_MODES__")
    )
    assert json.loads(payload) == expected
    assert (
        get_metric_metadata("pearson_r").input_mode is MetricInputMode.PREDICTOR_TARGET
    )


def test_stats_compatibility_package_does_not_shadow_core_metrics():
    package_root = REPO_ROOT / "packages" / "heldtospec-stats"
    package_config = (package_root / "pyproject.toml").read_text(encoding="utf-8")
    assert '[project.entry-points."heldtospec.metrics"]' not in package_config

    package_source = package_root / "src"
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        [str(package_source), environment.get("PYTHONPATH", "")]
    )
    code = """
import json
import heldtospec.metrics
from heldtospec.registry import get_metric_metadata

before = {
    name: get_metric_metadata(name).callable.__module__
    for name in ("ks_test", "population_stability_index")
}
import heldtospec_stats
after = {
    name: get_metric_metadata(name).callable.__module__
    for name in ("ks_test", "population_stability_index")
}
print("__ORIGINS__" + json.dumps({"before": before, "after": after}))
"""

    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    payload = next(
        line.removeprefix("__ORIGINS__")
        for line in completed.stdout.splitlines()
        if line.startswith("__ORIGINS__")
    )
    origins = json.loads(payload)
    expected = {
        "ks_test": "heldtospec.metrics.stats",
        "population_stability_index": "heldtospec.metrics.stats",
    }
    assert origins == {"before": expected, "after": expected}


def test_windowed_slice_metric_runs_once_per_window(window_source):
    from heldtospec.cli import run_pipeline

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
    from heldtospec.cli import run_pipeline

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


def test_planning_rejects_a_predictor_metric_on_a_column_scope(window_source):
    config = _config(window_source, checks=["pearson_r"])
    task = config.analysis_tasks[0]
    task.scope = "each_column"
    task.scope_options = {}

    with pytest.raises(ConfigError, match="predictor/target input.*each_column"):
        build_execution_plan(config, degradation_mode="strict")


def test_planning_accepts_a_predictor_metric_on_a_predictor_scope(window_source):
    config = _config(window_source, checks=["pearson_r"])
    task = config.analysis_tasks[0]
    task.scope = "predictor_target_correlation"
    task.scope_options = {
        "target_cols": ["amount"],
        "predictor_cols": ["ts"],
    }

    plan = build_execution_plan(config, degradation_mode="strict")

    assert plan.tasks[0].metrics[0].input_mode is MetricInputMode.PREDICTOR_TARGET


def test_planning_rejects_a_slice_metric_on_a_predictor_scope(window_source):
    config = _config(window_source, checks=["row_count"])
    task = config.analysis_tasks[0]
    task.scope = "predictor_target_correlation"
    task.scope_options = {
        "target_cols": ["amount"],
        "predictor_cols": ["ts"],
    }

    with pytest.raises(ConfigError, match="slice input.*predictor/target pairs"):
        build_execution_plan(config, degradation_mode="strict")
