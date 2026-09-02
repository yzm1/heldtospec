"""Contracts for result normalization and baseline comparison in the runner."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.actions import ResultAction
from heldtospec.cli.runner import (
    _apply_baseline_comparison,
    _baseline_observation,
    _ensure_checks_executed,
    _resolve_result_actions,
)
from heldtospec.config import RootConfig
from heldtospec.errors import ExitCode


def action(name: str) -> ResultAction:
    return ResultAction(name=name, callback=lambda _result: None)


def test_result_actions_reject_untyped_callbacks_and_append_configured_outputs():
    config = RootConfig(outputs=[{"type": "json", "path": "results.json"}])
    with pytest.raises(TypeError, match="ResultAction"):
        _resolve_result_actions(
            config,
            ["not-an-action"],  # type: ignore[list-item]
            execute_configured_outputs=False,
            validate_only=False,
        )

    configured = action("configured")
    declared = action("declared")
    with patch(
        "heldtospec.cli.runner.configured_output_actions", return_value=(configured,)
    ):
        assert _resolve_result_actions(
            config,
            [declared],
            execute_configured_outputs=True,
            validate_only=False,
        ) == (declared, configured)


def test_green_run_with_no_metric_records_becomes_an_explicit_config_error():
    frame, exit_code = _ensure_checks_executed([], ExitCode.SUCCESS)

    assert exit_code == ExitCode.CONFIG_ERROR
    assert frame["metric"].to_list() == ["NO_CHECKS_EXECUTED"]
    assert frame["error"][0] == "Pipeline completed without executing any metric checks"


def test_baseline_observation_ignores_errors_missing_history_and_non_numeric_values():
    store = MagicMock()
    assert (
        _baseline_observation(
            {"metric": "TASK_EXECUTION_ERROR", "error": "broken"}, store, 5
        )
        is None
    )

    store.get_baseline_metric.return_value = []
    assert _baseline_observation({"metric": "count", "value": 1}, store, 5) is None

    store.get_baseline_metric.return_value = [1.0]
    assert _baseline_observation({"metric": "count", "value": None}, store, 5) is None
    assert (
        _baseline_observation({"metric": "count", "value": "not numeric"}, store, 5)
        is None
    )


@pytest.mark.parametrize(
    ("value", "baseline", "expected_change"),
    [(0.0, [0.0], 0.0), (2.0, [0.0], float("inf")), (3.0, [1.0, 2.0], 100.0)],
)
def test_baseline_observation_handles_zero_and_regular_averages(
    value, baseline, expected_change
):
    scalar = MagicMock()
    scalar.item.return_value = value
    store = MagicMock()
    store.get_baseline_metric.return_value = baseline
    observation = _baseline_observation(
        {"task_name": "task", "metric": "count", "column": "id", "value": scalar},
        store,
        5,
    )

    assert observation is not None
    message, column, absolute_change = observation
    assert "col=id" in message
    assert column == "id"
    assert absolute_change == expected_change


def test_baseline_comparison_skips_absent_observations_and_enforces_tolerance():
    frame = pl.DataFrame({"metric": ["count"], "value": [5.0]})
    records = [
        {"metric": "ignored", "value": 1.0},
        {"metric": "count", "column": "id", "value": 5.0},
    ]
    violations = []
    store = MagicMock()
    with (
        patch("heldtospec.cli.runner.ResultStore", return_value=store),
        patch(
            "heldtospec.cli.runner._baseline_observation",
            side_effect=[None, ("changed", "id", 25.0)],
        ),
    ):
        returned_frame, exit_code, returned_store = _apply_baseline_comparison(
            frame,
            records,
            violations,
            ExitCode.SUCCESS,
            enabled=True,
            db_path="history.db",
            baseline_runs=5,
            tolerance=10.0,
        )

    assert returned_frame is frame
    assert returned_store is store
    assert exit_code == ExitCode.THRESHOLD_VIOLATION
    assert violations[0].metric == "count:baseline_deviation_pct"
    assert violations[0].column == "id"


def test_baseline_store_failure_becomes_a_machine_readable_data_error():
    records: list[dict] = []
    with patch("heldtospec.cli.runner.ResultStore", side_effect=OSError("locked")):
        frame, exit_code, store = _apply_baseline_comparison(
            pl.DataFrame(),
            records,
            [],
            ExitCode.SUCCESS,
            enabled=True,
            db_path="history.db",
            baseline_runs=5,
            tolerance=None,
        )

    assert exit_code == ExitCode.DATA_ERROR
    assert store is None
    assert frame["metric"].to_list() == ["HISTORY_BASELINE_ERROR"]
    assert frame["error"].to_list() == ["locked"]
