from dataclasses import FrozenInstanceError

import polars as pl
import pytest

from heldtospec.actions import (
    ResultAction,
    configured_output_actions,
    execute_result_actions,
)
from heldtospec.api import ValidationResult
from heldtospec.errors import ConfigError, ExitCode, OperationCancelledError
from heldtospec.retry import RetryPolicy


def _result(exit_code: ExitCode = ExitCode.SUCCESS) -> ValidationResult:
    return ValidationResult.from_pipeline(pl.DataFrame(), exit_code)


def test_action_descriptor_and_retry_policy_are_immutable():
    action = ResultAction(
        "notify",
        lambda result: None,
        details={"destination": "ops"},
        retry_policy=RetryPolicy(max_attempts=2, initial_delay=0),
    )

    with pytest.raises(FrozenInstanceError):
        action.required = True  # type: ignore[misc]
    with pytest.raises(TypeError):
        action.details["destination"] = "elsewhere"  # type: ignore[index]
    with pytest.raises(FrozenInstanceError):
        action.retry_policy.max_attempts = 5  # type: ignore[misc,union-attr]


def test_actions_are_ordered_and_receive_one_canonical_result():
    result = _result()
    observed: list[tuple[str, ValidationResult, list[str]]] = []

    def observe(name: str):
        def callback(current: ValidationResult) -> None:
            observed.append(
                (
                    name,
                    current,
                    [item["name"] for item in current.action_outcomes],
                )
            )

        return callback

    execute_result_actions(
        result,
        (
            ResultAction("first", observe("first")),
            ResultAction("second", observe("second")),
        ),
    )

    assert [item[0] for item in observed] == ["first", "second"]
    assert all(item[1] is result for item in observed)
    assert observed[0][2] == []
    assert observed[1][2] == ["first"]
    assert [item["status"] for item in result.action_outcomes] == [
        "success",
        "success",
    ]


def test_optional_action_failure_preserves_validation_and_overall_exit():
    result = _result(ExitCode.THRESHOLD_VIOLATION)

    def fail(current: ValidationResult) -> None:
        raise RuntimeError("delivery failed")

    execute_result_actions(result, (ResultAction("notify", fail),))

    assert result.validation_exit_code == ExitCode.THRESHOLD_VIOLATION
    assert result.exit_code == ExitCode.THRESHOLD_VIOLATION
    assert result.action_outcomes[0]["status"] == "failure"


def test_required_action_failure_changes_only_overall_exit_policy():
    result = _result(ExitCode.THRESHOLD_VIOLATION)

    def fail(current: ValidationResult) -> None:
        raise RuntimeError("delivery failed")

    execute_result_actions(
        result,
        (
            ResultAction(
                "required-notify",
                fail,
                required=True,
                failure_exit_code=ExitCode.PLUGIN_ERROR,
            ),
        ),
    )

    assert result.validation_exit_code == ExitCode.THRESHOLD_VIOLATION
    assert result.to_dict()["validation_status"] == "violation"
    assert result.exit_code == ExitCode.PLUGIN_ERROR
    assert result.status == "plugin_error"


def test_action_failure_cannot_hide_timeout_or_cancellation():
    for original in (ExitCode.TIMEOUT_ERROR, ExitCode.CANCELLED):
        result = _result(original)

        def fail(current: ValidationResult) -> None:
            raise RuntimeError("secondary failure")

        execute_result_actions(
            result,
            (
                ResultAction(
                    "required-output",
                    fail,
                    required=True,
                    failure_exit_code=ExitCode.PLUGIN_ERROR,
                ),
            ),
        )
        assert result.exit_code == original


def test_action_retry_records_one_terminal_outcome():
    result = _result()
    attempts = 0

    def transient(current: ValidationResult) -> None:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise OSError("try again")

    execute_result_actions(
        result,
        (
            ResultAction(
                "upload",
                transient,
                retry_policy=RetryPolicy(max_attempts=3, initial_delay=0, jitter=False),
            ),
        ),
    )

    assert attempts == 3
    assert result.action_outcomes == [
        {
            "name": "upload",
            "status": "success",
            "required": False,
            "error": None,
            "details": {},
        }
    ]


def test_cancellation_is_recorded_promoted_and_propagated():
    result = _result()

    def cancel(current: ValidationResult) -> None:
        raise OperationCancelledError()

    with pytest.raises(OperationCancelledError):
        execute_result_actions(result, (ResultAction("upload", cancel),))

    assert result.exit_code == ExitCode.CANCELLED
    assert result.validation_exit_code == ExitCode.SUCCESS
    assert result.action_outcomes[0]["status"] == "failure"


def test_configured_outputs_resolve_before_execution(monkeypatch):
    from heldtospec.output.registry import output_registry

    monkeypatch.setattr(
        output_registry,
        "get",
        lambda name: (_ for _ in ()).throw(KeyError(name)),
    )
    monkeypatch.setattr(output_registry, "list_available", lambda: ["json"])

    with pytest.raises(ConfigError, match="Unknown output type 'typo'.*json"):
        configured_output_actions([{"type": "typo"}])


def test_configured_output_policy_is_not_leaked_to_the_plugin(monkeypatch):
    from heldtospec.output.registry import output_registry

    observed: list[tuple[ValidationResult, dict[str, object]]] = []

    class CapturingOutput:
        def write(self, result, config):
            observed.append((result, config))

    monkeypatch.setattr(output_registry, "get", lambda name: CapturingOutput)
    actions = configured_output_actions(
        [
            {
                "type": "capture",
                "path": "result.json",
                "required": True,
                "retry": {"max_attempts": 2, "initial_delay": 0},
            }
        ]
    )
    result = _result()

    execute_result_actions(result, actions)

    assert observed == [(result, {"path": "result.json"})]
    assert result.action_outcomes[0]["required"] is True


@pytest.mark.parametrize(
    "config, message",
    [
        ({"path": "x"}, "requires a non-empty string 'type'"),
        ({"type": "json", "required": "yes"}, "must be true or false"),
        ({"type": "json", "retry": []}, "must be a mapping"),
        (
            {"type": "json", "retry": {"max_attempts": 0}},
            "invalid retry policy",
        ),
    ],
)
def test_malformed_configured_output_policy_fails_closed(config, message, monkeypatch):
    from heldtospec.output.registry import output_registry

    monkeypatch.setattr(output_registry, "get", lambda name: object)
    with pytest.raises(ConfigError, match=message):
        configured_output_actions([config])
