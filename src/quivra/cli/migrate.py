import argparse
import sys
from pathlib import Path

import yaml

from ..log import logger
from ..views.strategies import DEPRECATED_STRATEGIES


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

    if not config_data or "analysis_tasks" not in config_data:
        logger.info("No analysis_tasks found in config. Nothing to migrate.")
        return 0

    changes_made = False
    tasks = config_data.get("analysis_tasks", [])

    for task in tasks:
        view = task.get("view")
        if view in DEPRECATED_STRATEGIES:
            new_view = DEPRECATED_STRATEGIES[view]
            logger.info(
                f"Task '{task.get('name', 'unnamed')}': Migrating view '{view}' -> '{new_view}'"
            )
            task["view"] = new_view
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
