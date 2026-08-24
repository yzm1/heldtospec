import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

import polars as pl

from .capabilities import ScopeCapability
from .config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from .config.utils import get_all_metrics_from_task, parse_metric_spec
from .dag import build_dataset
from .errors import ConfigError, DataIngestError, DataJoinError
from .registry import get_all_metrics, get_metric_metadata, metric
from .scopes.strategies import get_scope
from .validation.codes import ValidationErrorCode
from .validation.models import (
    MetricValidationResult,
    ValidationIssue,
    ValidationResult,
    ValidationSummary,
)

logger = logging.getLogger(__name__)


def validate_data_source(
    ds: DataSourceDefinition, issues: list[ValidationIssue]
) -> pl.Schema | None:
    """
    Validates a single data source.
    Returns the schema if valid, None otherwise.
    """
    logger.info(f"Validating dataset '{ds.name}'...")
    try:
        # Attempt to build the dataset (lazy) to infer schema
        # This checks file existence, join logic, and schema compatibility
        lf = build_dataset(ds)
        schema = lf.collect_schema()
        logger.info(
            f"  [OK] Dataset '{ds.name}' is valid. Schema: {list(schema.names())}"
        )
        return schema
    except (FileNotFoundError, ConfigError, DataIngestError, DataJoinError) as e:
        msg = f"Dataset '{ds.name}' validation failed: {str(e)}"
        logger.error(f"  [FAIL] {msg}")
        issues.append(
            ValidationIssue(
                code=ValidationErrorCode.DATA_LOAD_ERROR,
                message=msg,
                severity="error",
                context={"dataset": ds.name},
                suggestion="Check file path, permissions, or file format.",
            )
        )
        return None
    except Exception as e:
        msg = f"Dataset '{ds.name}' validation failed with unexpected error: {str(e)}"
        logger.error(f"  [FAIL] {msg}")
        issues.append(
            ValidationIssue(
                code=ValidationErrorCode.INTERNAL_ERROR,
                message=msg,
                severity="error",
                context={"dataset": ds.name},
            )
        )
        return None


def validate_analysis_task(
    task: AnalysisTask,
    dataset_schemas: dict[str, pl.Schema],
    all_data_source_names: list[str],
    issues: list[ValidationIssue],
) -> bool:
    """
    Validates a single analysis task.

    Args:
        task: The task to validate
        dataset_schemas: Dictionary of valid dataset schemas (name -> schema)
        all_data_source_names: List of all defined data source names (valid or invalid)
        issues: List to append validation issues to
    """
    logger.info(f"Validating task '{task.name}'...")
    task_valid = True

    # Check dataset existence
    if task.data_source_name not in dataset_schemas:
        if task.data_source_name not in all_data_source_names:
            msg = f"Task '{task.name}' references unknown dataset '{task.data_source_name}'."
            logger.error(f"  [FAIL] {msg}")
            issues.append(
                ValidationIssue(
                    code=ValidationErrorCode.CONFIG_MISSING_FIELD,
                    message=msg,
                    context={"task": task.name},
                    suggestion="Add the missing data source to the 'data_sources' section.",
                )
            )
            task_valid = False
        else:
            logger.warning(
                f"  [SKIP] Skipping column validation for task '{task.name}' because dataset '{task.data_source_name}' failed validation."
            )
            # We continue to validate metrics even if dataset failed

    # Validate cross-table references
    if task.references:
        for alias, source_name in task.references.items():
            if source_name not in all_data_source_names:
                # Try to suggest similar names
                from difflib import get_close_matches

                suggestions = get_close_matches(
                    source_name, all_data_source_names, n=3, cutoff=0.6
                )
                error_msg = f"Task '{task.name}': references alias '{alias}' points to unknown data source '{source_name}'."
                if suggestions:
                    error_msg += (
                        f" Did you mean: {', '.join(repr(s) for s in suggestions)}?"
                    )
                logger.error(f"  [FAIL] {error_msg}")
                issues.append(
                    ValidationIssue(
                        code=ValidationErrorCode.CONFIG_INVALID,
                        message=error_msg,
                        context={"task": task.name, "reference": alias},
                        suggestion=f"Did you mean: {', '.join(repr(s) for s in suggestions)}?"
                        if suggestions
                        else "Check data_sources definition.",
                    )
                )
                task_valid = False

    # Check metrics existence and parameters
    try:
        metrics_with_params = get_all_metrics_from_task(task)
    except ConfigError as e:
        msg = f"Task '{task.name}' has invalid metric specification: {e}"
        logger.error(f"  [FAIL] {msg}")
        issues.append(
            ValidationIssue(
                code=ValidationErrorCode.CONFIG_INVALID,
                message=str(e),
                context={"task": task.name},
            )
        )
        task_valid = False
        metrics_with_params = []

    available_metrics = get_all_metrics()
    for metric_name, parameters in metrics_with_params:
        # Check metric exists
        if metric_name not in available_metrics:
            msg = f"Task '{task.name}' references unknown metric '{metric_name}'."
            logger.error(f"  [FAIL] {msg}")
            # Try to suggest similar metrics
            from difflib import get_close_matches

            suggestions = get_close_matches(
                metric_name, available_metrics, n=3, cutoff=0.6
            )

            issues.append(
                ValidationIssue(
                    code=ValidationErrorCode.CONFIG_INVALID,
                    message=msg,
                    context={"task": task.name, "metric": metric_name},
                    suggestion=f"Did you mean: {', '.join(suggestions)}?"
                    if suggestions
                    else "Check 'quivra list-metrics' for available metrics.",
                )
            )
            task_valid = False
            continue

        # Validate parameters against param_schema
        try:
            validate_metric_parameters(metric_name, parameters)
        except ConfigError as e:
            logger.error(f"  [FAIL] Task '{task.name}': {e}")
            issues.append(
                ValidationIssue(
                    code=ValidationErrorCode.CONFIG_INVALID,
                    message=str(e),
                    context={"task": task.name, "metric": metric_name},
                )
            )
            task_valid = False

    # Check column existence (if dataset schema is available)
    if task.data_source_name in dataset_schemas:
        schema = dataset_schemas[task.data_source_name]
        view_opts = task.scope_options or {}

        # Helper to detect regex/glob patterns, which may legitimately match
        # nothing at validation time.
        def is_regex(s: str) -> bool:
            return any(c in s for c in "*?[]^$")

        # Check column_metrics rules. These are the main way users target
        # columns, and they went entirely unvalidated - a config naming a
        # column that doesn't exist was reported as fully valid.
        rule_cols: list[str] = []
        for rule in task.column_metrics or []:
            rule_cols.extend(rule.cols or [])

        missing_rule_cols = [
            c for c in rule_cols if not is_regex(c) and c not in schema.names()
        ]
        if missing_rule_cols:
            msg = (
                f"Task '{task.name}' column_metrics reference missing columns: "
                f"{missing_rule_cols}"
            )
            logger.error(f"  [FAIL] {msg}")
            issues.append(
                ValidationIssue(
                    code=ValidationErrorCode.SCHEMA_MISMATCH,
                    message=msg,
                    context={"task": task.name, "missing": missing_rule_cols},
                    suggestion="Verify column names in the dataset schema or correct the configuration.",
                )
            )
            task_valid = False

        # Check 'columns' option if present (common in many strategies)
        if "columns" in view_opts:
            cols = view_opts["columns"]
            if isinstance(cols, str):
                cols = [c.strip() for c in cols.split(",")]

            if isinstance(cols, list):
                missing_cols = [
                    c for c in cols if not is_regex(c) and c not in schema.names()
                ]

                if missing_cols:
                    msg = f"Task '{task.name}' view options reference missing columns: {missing_cols}"
                    logger.error(f"  [FAIL] {msg}")
                    issues.append(
                        ValidationIssue(
                            code=ValidationErrorCode.SCHEMA_MISMATCH,
                            message=msg,
                            context={"task": task.name, "missing": missing_cols},
                            suggestion="Verify column names in the dataset schema or correct the configuration.",
                        )
                    )
                    task_valid = False

    if task_valid:
        logger.info(f"  [OK] Task '{task.name}' is valid.")

    return task_valid


def validate_config(config: RootConfig) -> ValidationResult:
    """
    Validates the configuration by checking:
    1. Data sources exist and are readable.
    2. Join keys exist in the source schemas.
    3. Datasets can be built (schema inference).
    4. Analysis tasks reference valid datasets.
    5. Metrics specified in tasks exist in the registry.
    6. Columns specified in tasks exist in the dataset schema.

    Returns:
        ValidationResult object containing validation details and issues.
    """
    logger.info("Starting configuration validation...")
    issues: list[ValidationIssue] = []
    dataset_schemas: dict[str, pl.Schema] = {}
    all_ds_names = [ds.name for ds in config.data_sources]

    # --- 1. Validate Datasets ---
    for ds in config.data_sources:
        schema = validate_data_source(ds, issues)
        if schema:
            dataset_schemas[ds.name] = schema

    # --- 2. Validate Tasks ---
    for task in config.analysis_tasks:
        validate_analysis_task(task, dataset_schemas, all_ds_names, issues)

    passed = len(issues) == 0

    if passed:
        logger.info("Validation successful! Configuration is valid.")
    else:
        logger.error("Validation failed! See errors above.")

    summary = ValidationSummary(
        status="passed" if passed else "failed",
        total_metrics=0,  # No metrics run in config validation
        passed=0,
        failed=0,
        skipped=0,
        error=len(issues),
        duration_seconds=0.0,  # Not tracking overall duration for now
    )

    return ValidationResult(
        validation_id=str(uuid.uuid4()),
        timestamp=datetime.now(timezone.utc),
        summary=summary,
        metrics=[],
        errors=issues,
    )


def _value_matches_type(value: Any, expected: type) -> bool:
    """Check a config value against a metric parameter's declared type.

    Two deliberate deviations from a bare `isinstance`, both forced by how
    YAML spells numbers:

    - YAML has no float literal distinct from int, so `ratio: 1` parses as an
      `int`. `isinstance(1, float)` is False, so a bare check rejected every
      round number written for a float parameter - the user has to know to
      write `1.0`. Python's numeric tower accepts an int wherever a float is
      wanted, and so do we.
    - `bool` is a subclass of `int`, so `isinstance(True, int)` is True and a
      YAML `true` sailed through as a number. For a numeric parameter that is
      a mistake, not a 1.

    Registration guarantees `expected` is one of str/int/float/bool/list/dict
    (see `registry._validate_parameters`), so there are no other cases.
    """
    if expected is bool:
        return isinstance(value, bool)
    if isinstance(value, bool):
        # Only a bool parameter may receive a bool.
        return False
    if expected is float:
        return isinstance(value, (int, float))
    return isinstance(value, expected)


def _signature_parameter_names(metric_name: str) -> set[str] | None:
    """The parameter names a metric's callable actually accepts.

    Returns None if the metric cannot be introspected, and an empty set for a
    metric that genuinely takes none. The data argument (`df` / `df_slice`) is
    passed positionally and is never a config parameter.
    """
    import inspect

    from .registry import get_all_metrics

    metric_fn = get_all_metrics().get(metric_name)
    if metric_fn is None:
        return None
    target = inspect.unwrap(metric_fn)
    if not callable(target):
        return None
    try:
        signature = inspect.signature(target)
    except (TypeError, ValueError):  # pragma: no cover - builtins etc.
        return None
    if any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in signature.parameters.values()
    ):
        return None  # **kwargs: the metric opted into anything

    # Drop the data argument by *position*, not by name. It is always the first
    # positional parameter, but the name varies - `df`, `df_slice`, and `_df`
    # all appear in this codebase - and a name-based exclusion missed `_df`,
    # so a metric written `def simple_metric(_df)` looked like it accepted a
    # parameter called `_df`.
    positional = [
        name
        for name, p in signature.parameters.items()
        if p.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
        and name != "self"
    ]
    data_argument = {positional[0]} if positional else set()
    return {
        name
        for name, p in signature.parameters.items()
        if name not in data_argument
        and name != "self"
        and p.kind
        not in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
    }


def validate_metric_parameters(metric_name: str, parameters: dict[str, Any]) -> None:
    """Validate provided parameters against metric's parameters schema.

    Args:
        metric_name: Name of the metric to validate parameters for
        parameters: Parameters provided in config

    Raises:
        ConfigError: If parameters are invalid or don't match schema

    Examples:
        >>> validate_metric_parameters("row_count", {})
        # No error - row_count has no parameters

        >>> validate_metric_parameters("regex_match", {"pattern": "^[A-Z]+$"})
        # No error - valid parameter

        >>> validate_metric_parameters("regex_match", {})
        ConfigError: Metric 'regex_match' missing required parameter: 'pattern'
    """
    # Get metric metadata
    try:
        metadata = get_metric_metadata(metric_name)
    except ConfigError as err:
        # Metric doesn't exist - this is checked elsewhere
        raise ConfigError(f"Unknown metric: '{metric_name}'") from err

    # No declared schema does not mean "takes nothing".
    #
    # `@register(parameters=...)` is optional, and several metrics take
    # arguments without declaring them - `schema_match(expected_schema)` and
    # `allowed_values(values)` among them. Treating an absent declaration as
    # "accepts no parameters" made the validator reject configs that run
    # perfectly:
    #
    #   validate_config on a CORRECT config -> 1 error(s)
    #     Metric 'allowed_values' does not accept parameters, but got: ['values']
    #   but the pipeline itself runs it fine -> exit 0
    #
    # So `quivra --validate-config` told users their working config was broken.
    # Falling back to the callable's own signature is the same approach
    # `execution/runner.py` uses to reject genuinely unknown parameters, and it
    # cannot drift away from the metric the way a hand-maintained list does.
    if not metadata.parameters:
        accepted = _signature_parameter_names(metric_name)
        if accepted is None:
            return  # cannot introspect; leave it to the runner
        unknown = sorted(set(parameters) - accepted)
        if unknown:
            if not accepted:
                # Keep the plainer wording for a metric that genuinely takes
                # nothing - "received unknown parameters ... valid: none" reads
                # worse than saying so directly.
                raise ConfigError(
                    f"Metric '{metric_name}' does not accept parameters, "
                    f"but got: {sorted(parameters.keys())}"
                )
            raise ConfigError(
                f"Metric '{metric_name}' received unknown parameters: {unknown}. "
                f"Valid parameters: {sorted(accepted)}"
            )
        return

    schema = metadata.parameters

    # Check for unknown parameters
    unknown_parameters = set(parameters.keys()) - set(schema.keys())
    if unknown_parameters:
        valid_params = list(schema.keys())
        raise ConfigError(
            f"Metric '{metric_name}' received unknown parameters: {sorted(unknown_parameters)}. "
            f"Valid parameters: {valid_params}"
        )

    # Check required parameters are provided
    missing_required = []
    for param_name, param_def in schema.items():
        is_required = param_def.get("required", False)
        if is_required and param_name not in parameters:
            missing_required.append(param_name)

    if missing_required:
        raise ConfigError(
            f"Metric '{metric_name}' missing required parameter(s): {missing_required}"
        )

    # Validate parameter types
    for param_name, param_value in parameters.items():
        param_def = schema[param_name]
        expected_type = param_def["type"]

        if not _value_matches_type(param_value, expected_type):
            raise ConfigError(
                f"Metric '{metric_name}' parameter '{param_name}' expected type "
                f"{expected_type.__name__}, got {type(param_value).__name__} "
                f"(value: {param_value})"
            )


def validate_metric_capabilities(
    task: AnalysisTask, strategy_capabilities: set[ScopeCapability] | None = None
) -> None:
    """
    Validates that all metrics in the task are compatible with the scope strategy's capabilities.

    Args:
        task: The analysis task containing metrics to validate
        strategy_capabilities: Optional set of capabilities provided by the strategy.
                             If None, they will be looked up from the task's strategy name.
    """
    if strategy_capabilities is None:
        try:
            scope_impl = get_scope(task.scope)
            provided_capabilities = scope_impl.provides_capabilities
        except ConfigError:
            # Scope validation is handled elsewhere
            return
    else:
        provided_capabilities = strategy_capabilities

    all_metrics = get_all_metrics_from_task(task)

    for metric_name, _ in all_metrics:
        # `get_metric_metadata` raises for an unknown metric rather than
        # returning None, so the `if not metadata: continue` guard that used
        # to sit here was dead code and an unknown metric escaped as a
        # ConfigError from this function - pre-empting the dedicated
        # existence check in `validate_analysis_task`, which reports the same
        # problem with a "did you mean ...?" suggestion.
        try:
            metadata = get_metric_metadata(metric_name)
        except ConfigError:
            continue

        if not metadata:
            continue

        required_capabilities = metadata.capabilities

        if not required_capabilities:
            continue

        # Check if scope provides ALL required capabilities
        missing = required_capabilities - provided_capabilities
        if missing:
            # Sorted, not set-ordered: capability sets iterate in a
            # per-process order, so the same misconfiguration produced a
            # differently-ordered message on every run - unreproducible in
            # tests, bug reports and CI diffs.
            missing_names = sorted(c.name for c in missing)
            required_names = sorted(c.name for c in required_capabilities)
            provided_names = sorted(c.name for c in provided_capabilities)
            raise ConfigError(
                f"Metric '{metric_name}' needs capabilities {required_names} "
                f"(Missing: {missing_names}) which are not provided "
                f"by scope '{task.scope}' (provides {provided_names})."
            )
