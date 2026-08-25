"""Post-validation actions over the canonical runtime result."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from functools import partial
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Callable, Iterable, Mapping

from .errors import (
    ConfigError,
    ExitCode,
    OperationCancelledError,
    TimeoutExpiredError,
)
from .log import logger
from .retry import RetryPolicy, execute_with_retry

if TYPE_CHECKING:
    from .api import ValidationResult


@dataclass(frozen=True, slots=True)
class ResultAction:
    """An effect that runs only after metric truth has been finalized.

    The descriptor is immutable so action identity and policy cannot change
    between planning and execution. The callback receives the one canonical
    ``ValidationResult`` instance observed by every downstream consumer.
    """

    name: str
    callback: Callable[[ValidationResult], None] = field(repr=False)
    required: bool = False
    failure_exit_code: ExitCode = ExitCode.DATA_ERROR
    details: Mapping[str, Any] = field(default_factory=dict)
    retry_policy: RetryPolicy | None = None
    implementation: Any | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("action name must be non-empty")
        if self.implementation is None:
            object.__setattr__(self, "implementation", self.callback)
        object.__setattr__(self, "details", MappingProxyType(dict(self.details)))


def execute_result_actions(
    result: ValidationResult, actions: Iterable[ResultAction]
) -> None:
    """Execute actions in declaration order and record every terminal outcome."""
    for action in actions:
        try:
            if action.retry_policy is None:
                action.callback(result)
            else:
                execute_with_retry(
                    partial(action.callback, result),
                    action.retry_policy,
                    context_msg=f"Action '{action.name}'",
                )
        except (OperationCancelledError, TimeoutExpiredError) as exc:
            semantic_exit = (
                ExitCode.CANCELLED
                if isinstance(exc, OperationCancelledError)
                else ExitCode.TIMEOUT_ERROR
            )
            result.record_action(
                action.name,
                "failure",
                required=action.required,
                error=str(exc),
                details=action.details,
                failure_exit_code=semantic_exit,
            )
            result.promote_exit_code(semantic_exit)
            raise
        except Exception as exc:
            logger.error("Action '%s' failed: %s", action.name, exc)
            result.record_action(
                action.name,
                "failure",
                required=action.required,
                error=str(exc),
                details=action.details,
                failure_exit_code=action.failure_exit_code,
            )
        else:
            result.record_action(
                action.name,
                "success",
                required=action.required,
                details=action.details,
            )


def configured_output_actions(
    outputs: Iterable[Mapping[str, Any]],
) -> tuple[ResultAction, ...]:
    """Resolve configured outputs into validated action descriptors.

    Resolution happens before data computation. A misspelled output type or
    invalid retry policy is therefore a configuration failure, not a late,
    silently skipped delivery attempt after an expensive run.
    """
    from .output.registry import output_registry

    actions: list[ResultAction] = []
    for index, raw_config in enumerate(outputs):
        config = deepcopy(dict(raw_config))
        output_type = config.pop("type", None)
        if not isinstance(output_type, str) or not output_type.strip():
            raise ConfigError(
                f"Output at index {index} requires a non-empty string 'type'"
            )

        required = config.pop("required", False)
        if not isinstance(required, bool):
            raise ConfigError(
                f"Output '{output_type}' field 'required' must be true or false"
            )

        retry_config = config.pop("retry", None)
        retry_policy = _parse_retry_policy(output_type, retry_config)
        try:
            plugin_cls = output_registry.get(output_type)
        except KeyError as error:
            available = ", ".join(sorted(output_registry.list_available()))
            raise ConfigError(
                f"Unknown output type '{output_type}'. Available types: {available}"
            ) from error

        def write_output(
            result: ValidationResult,
            *,
            target: type[Any] = plugin_cls,
            plugin_config: dict[str, Any] = config,
        ) -> None:
            target().write(result, deepcopy(plugin_config))

        actions.append(
            ResultAction(
                name=f"configured_output:{output_type}",
                callback=write_output,
                implementation=plugin_cls,
                required=required,
                failure_exit_code=ExitCode.PLUGIN_ERROR,
                details={"type": output_type},
                retry_policy=retry_policy,
            )
        )
    return tuple(actions)


def _parse_retry_policy(output_type: str, raw_config: Any) -> RetryPolicy | None:
    if raw_config is None:
        return None
    if not isinstance(raw_config, Mapping):
        raise ConfigError(f"Output '{output_type}' field 'retry' must be a mapping")

    allowed = {
        "max_attempts",
        "initial_delay",
        "max_delay",
        "backoff_factor",
        "jitter",
    }
    unknown = sorted(set(raw_config) - allowed)
    if unknown:
        raise ConfigError(
            f"Output '{output_type}' retry policy has unknown fields: "
            + ", ".join(unknown)
        )
    try:
        return RetryPolicy(**dict(raw_config))
    except (TypeError, ValueError) as error:
        raise ConfigError(
            f"Output '{output_type}' has an invalid retry policy: {error}"
        ) from error
