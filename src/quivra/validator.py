import logging
from typing import Any, Dict, List

import polars as pl

from .config import AnalysisTask, RootConfig
from .dag import build_dataset
from .errors import ConfigError, DataIngestError, DataJoinError
from .registry import get_all_metrics

logger = logging.getLogger(__name__)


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

    # --- 1. Validate Datasets ---
    for ds in config.data_sources:
        logger.info(f"Validating dataset '{ds.name}'...")
        try:
            # Attempt to build the dataset (lazy) to infer schema
            # This checks file existence, join logic, and schema compatibility
            lf = build_dataset(ds)
            schema = lf.collect_schema()
            dataset_schemas[ds.name] = schema
            logger.info(
                f"  [OK] Dataset '{ds.name}' is valid. Schema: {list(schema.names())}"
            )
        except (FileNotFoundError, ConfigError, DataIngestError, DataJoinError) as e:
            logger.error(f"  [FAIL] Dataset '{ds.name}' validation failed: {e}")
            is_valid = False
        except Exception as e:
            logger.error(
                f"  [FAIL] Dataset '{ds.name}' validation failed with unexpected error: {e}"
            )
            is_valid = False

    # --- 2. Validate Tasks ---
    for task in config.analysis_tasks:
        logger.info(f"Validating task '{task.name}'...")
        task_valid = True

        # Check dataset existence
        if task.data_source_name not in dataset_schemas:
            if task.data_source_name not in [ds.name for ds in config.data_sources]:
                logger.error(
                    f"  [FAIL] Task '{task.name}' references unknown dataset '{task.data_source_name}'."
                )
                task_valid = False
                is_valid = False
            else:
                logger.warning(
                    f"  [SKIP] Skipping column validation for task '{task.name}' because dataset '{task.data_source_name}' failed validation."
                )
                # We continue to validate metrics even if dataset failed

        # Check metrics existence
        # Collect all metrics referenced in the task
        referenced_metrics = set(task.default_metrics)
        for rule in task.column_metrics:
            referenced_metrics.update(rule.metrics)

        available_metrics = get_all_metrics()
        for metric_name in referenced_metrics:
            if metric_name not in available_metrics:
                logger.error(
                    f"  [FAIL] Task '{task.name}' references unknown metric '{metric_name}'."
                )
                task_valid = False
                is_valid = False

        # Check column existence (if dataset schema is available)
        if task.data_source_name in dataset_schemas:
            schema = dataset_schemas[task.data_source_name]
            # This is a simplified check.
            # View strategies might transform columns, so we should ideally apply the view strategy too.
            # However, view strategies are dynamic.
            # For now, we check if the columns mentioned in the strategy options exist in the base dataset.
            # This depends on the strategy.

            # NOTE: Column validation is conservative here because view strategies can transform schemas.
            # For now, we can't easily validate columns without knowing the strategy internals.
            # But we can check if the task *output* columns (if specified?) match?
            # The config doesn't specify output columns, it specifies a view strategy.

            # If the strategy is 'column_global' or 'grouped_column', it usually iterates over columns.
            # If the task has specific column filters (not in current config model?), we would check them.

            # Let's check 'column_metrics' if it exists in the task (it's a dict of col -> metrics)
            # Wait, AnalysisTask has `metrics` (list of strings) and `view` (ViewStrategyConfig).
            # The `ViewStrategyConfig` has `options` (dict).

            # Example: slice_column_iterative has 'columns' option.
            view_opts = task.strategy_options or {}
            if "columns" in view_opts:
                cols = view_opts["columns"]
                if isinstance(cols, str):
                    cols = [c.strip() for c in cols.split(",")]

                if isinstance(cols, list):
                    missing_cols = [c for c in cols if c not in schema.names()]
                    if missing_cols:
                        logger.error(
                            f"  [FAIL] Task '{task.name}' view options reference missing columns: {missing_cols}"
                        )
                        task_valid = False
                        is_valid = False

        if task_valid:
            logger.info(f"  [OK] Task '{task.name}' is valid.")

    if is_valid:
        logger.info("Validation successful! Configuration is valid.")
    else:
        logger.error("Validation failed! See errors above.")

    return is_valid
