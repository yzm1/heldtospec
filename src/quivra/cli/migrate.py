import argparse
import shutil
import sys
from pathlib import Path
from typing import Optional

import yaml

from ..config.versioning import ConfigMigrator, SchemaVersion
from ..errors import ExitCode
from ..log import logger


def migrate_config(
    config_path: Path,
    output_path: Path | None = None,
    dry_run: bool = False,
    backup: bool = False,
) -> int:
    """
    Migrates a configuration file to the latest schema version.
    """
    if not config_path.exists():
        logger.error(f"Config file not found: {config_path}")
        return 1

    try:
        raw_content = config_path.read_text(encoding="utf-8")
        raw_data = yaml.safe_load(raw_content)
    except Exception as e:
        logger.error(f"Failed to load config file: {e}")
        return 1

    if not raw_data:
        logger.info("Empty config file. Nothing to migrate.")
        return 0

    migrator = ConfigMigrator()

    try:
        current_version = migrator.detect_version(raw_data)
        target_version = migrator.target_version

        if current_version == target_version:
            logger.info(
                f"Config is already at version {target_version}. No migration needed."
            )
            return 0

        logger.info(
            f"Migrating {config_path} from {current_version} to {target_version}..."
        )

        # Perform migration in memory
        new_data = migrator.migrate(
            raw_data, dry_run=False
        )  # dry_run handled by saving logic

        # Serialize
        new_content = yaml.dump(new_data, sort_keys=False)

        if dry_run:
            logger.info("Dry run enabled. Migration output preview:")
            print("---")
            print(new_content)
            print("---")
            return 0

        # Backup
        if backup:
            backup_path = config_path.with_suffix(f"{config_path.suffix}.bak")
            logger.info(f"Creating backup at {backup_path}")
            shutil.copy2(config_path, backup_path)

        # Write output
        target_path = output_path or config_path
        target_path.write_text(new_content, encoding="utf-8")
        logger.info(f"Successfully wrote migrated config to {target_path}")

        return 0

    except Exception as e:
        logger.error(f"Migration failed: {e}")
        return 1


# Register commands for CLI integration
def register_migrate_commands(subparsers):
    parser = subparsers.add_parser(
        "migrate",
        help="Migrate configuration files to the latest version",
        description="Updates configuration files from older schema versions (e.g., v0.1) to the current version.",
    )
    parser.add_argument(
        "config", type=Path, help="Path to the configuration file to migrate"
    )
    parser.add_argument(
        "-o", "--output", type=Path, help="Output path (defaults to overwriting input)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate migration and print result without saving",
    )
    parser.add_argument(
        "--backup",
        action="store_true",
        help="Create a backup (.bak) of the original file before overwriting",
    )

    def handler(args):
        return migrate_config(
            args.config,
            output_path=args.output,
            dry_run=args.dry_run,
            backup=args.backup,
        )

    parser.set_defaults(func=handler)

def handle_migrate_command(args) -> ExitCode:
    result = migrate_config(
        args.config,
        output_path=args.output,
        dry_run=args.dry_run,
        backup=args.backup,
    )
    return ExitCode.SUCCESS if result == 0 else ExitCode.CONFIG_ERROR

from ..errors import ExitCode

def handle_migrate_command(args) -> ExitCode:
    """Entry point for the migrate command."""
    ret = migrate_config(
        args.config,
        output_path=args.output,
        dry_run=args.dry_run,
        backup=args.backup,
    )
    return ExitCode.SUCCESS if ret == 0 else ExitCode.CONFIG_ERROR
