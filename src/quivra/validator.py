import logging
from typing import Any, Dict, List

import polars as pl

from .capabilities import ViewCapability
from .config import AnalysisTask, FileSource, RootConfig
from .config_utils import get_all_metrics_from_task, parse_metric_spec
from .dag import build_dataset
from .errors import ConfigError, DataIngestError, DataJoinError
from .registry import get_all_metrics, get_metric_metadata, metric

logger = logging.getLogger(__name__)


def validate_data_source(ds: FileSource) -> pl.Schema | None:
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
        logger.error(f"  [FAIL] Dataset '{ds.name}' validation failed: {e}")
        return None
    except Exception as e:
        logger.error(
            f"  [FAIL] Dataset '{ds.name}' validation failed with unexpected error: {e}"
        )
        return None


def validate_analysis_task(
    task: AnalysisTask,
    dataset_schemas: dict[str, pl.Schema],
    all_data_source_names: list[str],
) -> bool:
    """
    Validates a single analysis task.

    Args:
        task: The task to validate
        dataset_schemas: Dictionary of valid dataset schemas (name -> schema)
        all_data_source_names: List of all defined data source names (valid or invalid)
    """
    logger.info(f"Validating task '{task.name}'...")
    task_valid = True

    # Check dataset existence
    if task.data_source_name not in dataset_schemas:
        if task.data_source_name not in all_data_source_names:
            logger.error(
                f"  [FAIL] Task '{task.name}' references unknown dataset '{task.data_source_name}'."
            )
            task_valid = False
        else:
            logger.warning(
                f"  [SKIP] Skipping column validation for task '{task.name}' because dataset '{task.data_source_name}' failed validation."
            )
            # We continue to validate metrics even if dataset failed

    # Check metrics existence and parameters
    try:
        metrics_with_params = get_all_metrics_from_task(task)
    except ConfigError as e:
        logger.error(
            f"  [FAIL] Task '{task.name}' has invalid metric specification: {e}"
        )
        task_valid = False
        metrics_with_params = []

    available_metrics = get_all_metrics()
    for metric_name, parameters in metrics_with_params:
        # Check metric exists
        if metric_name not in available_metrics:
            logger.error(
                f"  [FAIL] Task '{task.name}' references unknown metric '{metric_name}'."
            )
            task_valid = False
            continue

        # Validate parameters against param_schema
        try:
            validate_metric_parameters(metric_name, parameters)
        except ConfigError as e:
            logger.error(f"  [FAIL] Task '{task.name}': {e}")
            task_valid = False

    # Check column existence (if dataset schema is available)
    if task.data_source_name in dataset_schemas:
        schema = dataset_schemas[task.data_source_name]
        view_opts = task.strategy_options or {}

        # Check 'columns' option if present (common in many strategies)
        if "columns" in view_opts:
            cols = view_opts["columns"]
            if isinstance(cols, str):
                cols = [c.strip() for c in cols.split(",")]

            if isinstance(cols, list):
                # Helper to detect regex
                def is_regex(s):
                    return any(c in s for c in "*?[]^$")

                missing_cols = [
                    c for c in cols if not is_regex(c) and c not in schema.names()
                ]

                if missing_cols:
                    logger.error(
                        f"  [FAIL] Task '{task.name}' view options reference missing columns: {missing_cols}"
                    )
                    task_valid = False

    if task_valid:
        logger.info(f"  [OK] Task '{task.name}' is valid.")

    return task_valid


def validate_config(config: RootConfig) -> bool:
    """
    Validates the configuration by checking:
    1. Data sources exist and are readable.
    2. Join keys exist in the source schemas.
    3. Datasets can be built (schema inference).
    4. Analysis tasks reference valid datasets.
    5. Metrics specified in tasks exist in the registry.
    6. Columns specified in tasks exist in the dataset schema.

    Returns True if valid, False otherwise.
    """
    logger.info("Starting configuration validation...")
    is_valid = True
    dataset_schemas: dict[str, pl.Schema] = {}
    all_ds_names = [ds.name for ds in config.data_sources]

    # --- 1. Validate Datasets ---
    for ds in config.data_sources:
        schema = validate_data_source(ds)
        if schema:
            dataset_schemas[ds.name] = schema
        else:
            is_valid = False

    # --- 2. Validate Tasks ---
    for task in config.analysis_tasks:
        if not validate_analysis_task(task, dataset_schemas, all_ds_names):
            is_valid = False

    if is_valid:
        logger.info("Validation successful! Configuration is valid.")
    else:
        logger.error("Validation failed! See errors above.")

    return is_valid


def validate_metric_parameters(metric_name: str, parameters: dict[str, Any]) -> None:
    """Validate provided parameters against metric's param_schema.

    Args:
        metric_name: Name of the metric to validate parameters for
        parameters: Parameters provided in config

    Raises:
        ConfigError: If parameters are invalid or don't match param_schema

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
    except ConfigError:
        # Metric doesn't exist - this is checked elsewhere
        raise ConfigError(f"Unknown metric: '{metric_name}'")

    # If metric has no param_schema, it shouldn't receive parameters
    if metadata.param_schema is None:
        if parameters:
            raise ConfigError(
                f"Metric '{metric_name}' does not accept parameters, "
                f"but got: {list(parameters.keys())}"
            )
        return

    schema = metadata.param_schema

    # Check for unknown parameters
    unknown = set(parameters.keys()) - set(schema.keys())
    if unknown:
        valid_params = list(schema.keys())
        raise ConfigError(
            f"Metric '{metric_name}' received unknown parameters: {sorted(unknown)}. "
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

        if not isinstance(param_value, expected_type):
            raise ConfigError(
                f"Metric '{metric_name}' parameter '{param_name}' expected type "
                f"{expected_type.__name__}, got {type(param_value).__name__} "
                f"(value: {param_value})"
            )


def validate_metric_capabilities(
    task_config: AnalysisTask, strategy_capabilities: set[ViewCapability]
):
    """
    Validates that all metrics in the task are compatible with the strategy's capabilities.
    Raises ConfigError if a metric requires capabilities not provided by the strategy.
    """
    # Use helper to get all metrics (including parameterized ones)
    all_metrics_in_task = get_all_metrics_from_task(task_config)
    
    for metric_spec in all_metrics_in_task:
        # metric_spec is (name, params) tuple from get_all_metrics_from_task
        metric_name = metric_spec[0]
        
        try:
            metadata = get_metric_metadata(metric_name)
            required_caps = metadata.capabilities

            if required_caps is None:
                logger.debug(
                    f"Metric '{metric_name}' in task '{task_config.name}' no 'requires_capabilities'. Skipping."
                )
                continue
            if not isinstance(required_caps, set):
                logger.error(
                    f"Metric '{metric_name}' 'requires_capabilities' not a set. Type: {type(required_caps)}."
                )
                continue
            if not required_caps.issubset(strategy_capabilities):
                missing_caps = required_caps - strategy_capabilities
                raise ConfigError(
                    f"Task '{task_config.name}': Metric '{metric_name}' needs { {str(c) for c in required_caps} } "
                    f"not fully met by strategy '{task_config.data_view_strategy}' (provides { {str(c) for c in strategy_capabilities} }). "
                    f"Missing: { {str(c) for c in missing_caps} }."
                )
        except ConfigError as e:
            raise e
        except Exception as e:
            raise ConfigError(
                f"Error validating capabilities for metric '{metric_name}' in task '{task_config.name}': {e}"
            ) from e
