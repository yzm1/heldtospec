import argparse
import sys
from pathlib import Path

import yaml

from ..config import RootConfig
from ..config.v2.migrate import migrate_v1_to_v2
from ..log import logger


def migrate_config(
    config_path: Path, output_path: Path | None = None, dry_run: bool = False
) -> int:
    """
    Migrates a configuration file to the latest version (v2).
    """
    if not config_path.exists():
        logger.error(f"Config file not found: {config_path}")
        return 1

    try:
        with open(config_path, encoding="utf-8") as f:
            raw_data = yaml.safe_load(f)
    except Exception as e:
        logger.error(f"Failed to load config file: {e}")
        return 1

    if not raw_data:
        logger.info("Empty config file. Nothing to migrate.")
        return 0

    # Check version
    if raw_data.get("version") == "2":
        logger.info("Config is already version 2. No migration needed.")
        return 0

    logger.info(f"Migrating {config_path} to DSL v2...")

    try:
        # Load as v1
        v1_config = RootConfig.model_validate(raw_data)
        
        # Migrate to v2
        v2_config = migrate_v1_to_v2(v1_config)
        
        # Convert to dict
        v2_data = v2_config.model_dump(by_alias=True, exclude_none=True)
        
    except Exception as e:
        logger.error(f"Migration failed: {e}")
        return 1

    if dry_run:
        logger.info("Dry run: No changes saved.")
        # Print preview?
        print(yaml.dump(v2_data, sort_keys=False, indent=2))
        return 0

    out_file = output_path or config_path
    try:
        with open(out_file, "w", encoding="utf-8") as f:
            yaml.dump(
                v2_data, f, sort_keys=False, indent=2, default_flow_style=False
            )
        logger.info(f"Successfully migrated configuration to {out_file}")
        return 0
    except Exception as e:
        logger.error(f"Failed to save migrated config: {e}")
        return 1
