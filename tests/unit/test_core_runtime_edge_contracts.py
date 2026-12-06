"""Edge contracts that prevent silent corruption at the runtime boundary."""

from importlib import import_module
from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.actions import ResultAction, configured_output_actions
from heldtospec.api import ValidationResult, validate
from heldtospec.config import RootConfig
from heldtospec.errors import ConfigError, ExitCode
from heldtospec.results import ExecutionStatus, TaskResult
from heldtospec.validation.thresholds import ThresholdViolation


def test_action_identity_cannot_be_blank():
    with pytest.raises(ValueError, match="non-empty"):
        ResultAction("   ", lambda _result: None)


def test_output_retry_policy_rejects_unknown_fields_before_execution():
    with pytest.raises(ConfigError, match="unknown fields: forever"):
        configured_output_actions(
            [{"type": "json", "retry": {"max_attempts": 2, "forever": True}}]
        )


def test_explicit_validation_exit_code_survives_a_required_action_failure():
    result = ValidationResult(
        results=pl.DataFrame(),
        exit_code=ExitCode.PLUGIN_ERROR,
        validation_exit_code=ExitCode.THRESHOLD_VIOLATION,
    )

    assert result.passed is False
    assert result.exit_code == ExitCode.PLUGIN_ERROR
    assert result.validation_exit_code == ExitCode.THRESHOLD_VIOLATION


def test_record_details_normalize_invalid_json_and_null_to_objects():
    result = ValidationResult.from_pipeline(
        pl.DataFrame(
            {
                "metric": ["bad_details", "null_details"],
                "value": [1, 2],
                "details": ["{not-json", None],
            }
        ),
        ExitCode.SUCCESS,
    )

    records = result.to_dict()["records"]
    assert records[0]["details"] == {"text": "{not-json"}
    assert records[1]["details"] == {}


def test_html_preview_has_a_text_fallback_when_rich_rendering_fails():
    class Preview:
        def _repr_html_(self):
            raise RuntimeError("renderer unavailable")

        def __str__(self):
            return "plain preview"

    class Frame:
        def __len__(self):
            return 1

        def head(self, _count):
            return Preview()

    result = ValidationResult(results=Frame())  # type: ignore[arg-type]

    assert "<pre>plain preview</pre>" in result._repr_html_()


def test_empty_html_result_omits_the_preview_section():
    result = ValidationResult(results=pl.DataFrame())

    assert "View Results Preview" not in result._repr_html_()


def test_boolean_metric_values_remain_boolean_at_the_public_boundary():
    result = ValidationResult.from_pipeline(
        pl.DataFrame({"metric": ["is_valid"], "value": [True]}),
        ExitCode.SUCCESS,
    )

    record = result.to_dict()["records"][0]
    assert record["value"] is True
    assert record["status"] == "passed"


def test_validate_adapts_legacy_runner_tuples_to_the_canonical_result():
    frame = pl.DataFrame({"metric": ["row_count"], "value": [2]})
    config = RootConfig()

    with (
        patch("heldtospec.api.discover_and_load_all_metrics"),
        patch.object(
            import_module("heldtospec.cli.main"),
            "run_pipeline",
            return_value=(frame, ExitCode.SUCCESS, []),
        ),
    ):
        result = validate(config)

    assert type(result) is ValidationResult
    assert result.results.equals(frame)
    assert result.config is config


def test_task_html_reports_when_more_than_ten_violations_are_truncated():
    violations = [
        ThresholdViolation("row_count", None, index, "min", 20) for index in range(12)
    ]
    task = TaskResult(
        task_name="many-violations",
        status=ExecutionStatus.FAILURE,
        violations=violations,
    )

    html = task._repr_html_()
    assert html.count("<li>") == 11
    assert "... and 2 more" in html
