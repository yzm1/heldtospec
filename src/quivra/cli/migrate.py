import argparse
import sys
from pathlib import Path

import yaml

from ..log import logger

# Hardcoded mapping of deprecated strategies for migration
DEPRECATED_STRATEGIES: dict[str, str] = {
    # Internal names -> New Scopes
    "column_global": "each_column",
    "grouped_column_iterative": "per_group",
    "slice_column_iterative": "column_range",
    "slice_aggregate": "table",
    "predictor_target_correlation": "correlation",
    # Old Aliases -> New Scopes
    "columns": "each_column",
    "grouped": "per_group",
    "aggregate": "table",
}


def migrate_config(
    config_path: Path, output_path: Path | None = None, dry_run: bool = False
) -> int:
    """
    Migrates a configuration file to the latest version.
    Currently updates deprecated view strategy names.
    """
    if not config_path.exists():
        logger.error(f"Config file not found: {config_path}")
        return 1

    try:
        with open(config_path, encoding="utf-8") as f:
            config_data = yaml.safe_load(f)
    except Exception as e:
        logger.error(f"Failed to load config file: {e}")
        return 1

    if not config_data:
        logger.info("Empty config file. Nothing to migrate.")
        return 0

    changes_made = False

    # 1. Top-level renames
    if "data_sources" in config_data:
        logger.info("Migrating top-level key 'data_sources' -> 'sources'")
        config_data["sources"] = config_data.pop("data_sources")
        changes_made = True

    if "analysis_tasks" in config_data:
        logger.info("Migrating top-level key 'analysis_tasks' -> 'validate'")
        config_data["validate"] = config_data.pop("analysis_tasks")
        changes_made = True

    # 2. Task-level renames and value updates
    # We look in 'validate' (whether it was just renamed or already existed)
    tasks = config_data.get("validate", [])

    # Also check 'analysis_tasks' if for some reason both existed (unlikely but safe)
    # But we just popped it, so we only check 'validate'

    for task in tasks:
        # Rename default_metrics -> checks
        if "default_metrics" in task:
            logger.info(
                f"Task '{task.get('name', 'unnamed')}': Migrating key 'default_metrics' -> 'checks'"
            )
            task["checks"] = task.pop("default_metrics")
            changes_made = True

        # Rename view -> scope
        if "view" in task:
            logger.info(
                f"Task '{task.get('name', 'unnamed')}': Migrating key 'view' -> 'scope'"
            )
            task["scope"] = task.pop("view")
            changes_made = True

        # Update scope values (formerly view values)
        scope = task.get("scope")
        if scope in DEPRECATED_STRATEGIES:
            new_scope = DEPRECATED_STRATEGIES[scope]
            logger.info(
                f"Task '{task.get('name', 'unnamed')}': Migrating scope value '{scope}' -> '{new_scope}'"
            )
            task["scope"] = new_scope
            changes_made = True

    if not changes_made:
        logger.info("No deprecated configurations found. Config is up to date.")
        return 0

    if dry_run:
        logger.info("Dry run: No changes saved.")
        return 0

    out_file = output_path or config_path
    try:
        with open(out_file, "w", encoding="utf-8") as f:
            yaml.dump(
                config_data, f, sort_keys=False, indent=2, default_flow_style=False
            )
        logger.info(f"Successfully migrated configuration to {out_file}")
        return 0
    except Exception as e:
        logger.error(f"Failed to save migrated config: {e}")
        return 1
