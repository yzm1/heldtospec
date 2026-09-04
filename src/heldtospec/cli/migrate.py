from __future__ import annotations

import argparse
import logging
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from ..config.versioning import ConfigMigrator

logger = logging.getLogger(__name__)


from ..migrate.gx.generator import generate_config as generate_gx_config
from ..migrate.gx.parser import GXParser

if TYPE_CHECKING:
    pass


def migrate_config(
    config_path: Path,
    output_path: Path | None = None,
    dry_run: bool = False,
    backup: bool = False,
    no_backup: bool = False,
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
            # FORCE write if output_path is specified, even if version match?
            # Or just copy?
            if output_path:
                shutil.copy2(config_path, output_path)
            return 0

        if current_version > target_version:
            # The migrator logs "newer than supported ... proceeding without
            # migration" and hands the data straight back - and this function
            # then wrote it out anyway, round-tripping a config we admit we do
            # not understand through `yaml.dump` and losing every comment and
            # every bit of formatting in it, to produce a file identical in
            # meaning. Refusing is the only safe answer.
            logger.error(
                "Config %s is at version %s, which is newer than this version "
                "of heldtospec supports (%s). Refusing to rewrite it - upgrade "
                "heldtospec instead.",
                config_path,
                current_version,
                target_version,
            )
            return 1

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

        # Write output
        target_path = output_path or config_path

        # Back up before overwriting the user's own file.
        #
        # `--backup` existed but defaulted to off, so the default invocation -
        # `heldtospec migrate config my.yaml` - replaced the input irretrievably.
        # The author clearly saw the risk (the flag is there); it was just the
        # wrong way round. A backup is now written whenever we are about to
        # overwrite the *input*, which is the only destructive case: passing
        # `--output` destroys nothing, so nothing is copied. `--no-backup`
        # opts out.
        overwriting_input = target_path == config_path
        if not no_backup and (backup or overwriting_input):
            backup_path = config_path.with_suffix(f"{config_path.suffix}.bak")
            logger.info(f"Creating backup at {backup_path}")
            shutil.copy2(config_path, backup_path)
        target_path.write_text(new_content, encoding="utf-8")
        logger.info(f"Successfully wrote migrated config to {target_path}")

        return 0

    except Exception as e:
        logger.error(f"Migration failed: {e}")
        return 1


def migrate_gx(
    suite_path: Path, output_path: Path | None, dry_run: bool = False
) -> int:
    """Migrate a Great Expectations suite to valid HeldToSpec config."""
    parser = GXParser()
    try:
        suite = parser.parse_file(str(suite_path))
        result = generate_gx_config(
            suite, source_name="migrated_from_gx", file_path="REPLACE_WITH_DATA_PATH"
        )

        # Serialize first to ensure valid YAML
        config_yaml = yaml.dump(result.config, sort_keys=False)

        # Report to console
        supported_count = len(result.supported_specs)
        unsupported_count = len(result.unsupported_specs)

        try:
            from rich.console import Console
            from rich.panel import Panel
            from rich.syntax import Syntax
            from rich.table import Table

            console = Console()

            if dry_run:
                console.print(
                    Panel(
                        "PREVIEW MODE - No files will be written", style="bold yellow"
                    )
                )

            # Summary Table
            table = Table(
                title="Migration Summary", show_header=True, header_style="bold magenta"
            )
            table.add_column("Category", style="cyan")
            table.add_column("Count", justify="right")

            table.add_row(
                "Supported Expectations",
                str(supported_count),
                style="green" if supported_count > 0 else "",
            )
            table.add_row(
                "Unsupported Expectations",
                str(unsupported_count),
                style="red" if unsupported_count > 0 else "",
            )
            rate = result.success_rate
            table.add_row(
                "Success Rate",
                "n/a (no expectations)" if rate is None else f"{rate:.1%}",
            )

            console.print("\n")
            console.print(table)

            if result.unsupported_specs:
                console.print("\n[bold red]Unsupported Expectations:[/bold red]")
                unsupported_table = Table(show_header=True)
                unsupported_table.add_column("Type", style="red")
                # Group by type to keep it clean
                from collections import Counter

                counts = Counter(e.type for e in result.unsupported_specs)
                for exp_type, count in counts.items():
                    unsupported_table.add_row(f"{exp_type} ({count})")
                console.print(unsupported_table)
                console.print(
                    "\n[italic]These items were skipped. You may need to implement custom metrics for them.[/italic]"
                )

            if dry_run:
                console.print("\n[bold]Generated Configuration Preview:[/bold]")
                syntax = Syntax(config_yaml, "yaml", theme="monokai", line_numbers=True)
                console.print(syntax)
                return 0

        except ImportError:
            # Fallback for when rich is not available
            if dry_run:
                logger.info("PREVIEW MODE - No files will be written")

            if result.unsupported_specs:
                logger.warning(f"Found {unsupported_count} unsupported expectations:")
                for exp in result.unsupported_specs:
                    logger.warning(f"  - {exp.type}")
            rate = result.success_rate
            rendered = "n/a (no expectations)" if rate is None else f"{rate:.1%}"
            logger.info(
                f"Summary: {supported_count} supported, "
                f"{unsupported_count} unsupported ({rendered})"
            )

            if dry_run:
                print("--- Config Preview ---")
                print(config_yaml)
                print("----------------------")
                return 0

        if output_path is None:
            logger.error("Output path is required unless using --dry-run/--preview")
            return 1

        with open(output_path, "w") as f:
            f.write(config_yaml)

        logger.info(f"HeldToSpec configuration saved to {output_path}")
        return 0
    except Exception as e:
        logger.error(f"GX Migration failed: {e}")
        return 1


# Register commands for CLI integration
def register_migrate_commands(subparsers: argparse._SubParsersAction) -> None:
    migrate_parser = subparsers.add_parser(
        "migrate",
        help="Migrate configurations",
        description="Migration tools for HeldToSpec configurations and external formats.",
    )

    migrate_subparsers = migrate_parser.add_subparsers(
        dest="migrate_type", required=True, help="Type of migration"
    )

    # 'config' subcommand
    config_parser = migrate_subparsers.add_parser(
        "config", help="Upgrade HeldToSpec config file version"
    )
    config_parser.add_argument(
        "config", type=Path, help="Path to the configuration file to migrate"
    )
    config_parser.add_argument(
        "-o", "--output", type=Path, help="Output path (defaults to overwriting input)"
    )
    config_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate migration and print result without saving",
    )
    config_parser.add_argument(
        "--backup",
        action="store_true",
        help=(
            "Create a backup (.bak) of the original file. Already on by "
            "default when migrating in place; use --no-backup to skip it."
        ),
    )
    config_parser.add_argument(
        "--no-backup",
        action="store_true",
        help="Overwrite the input without keeping a .bak copy.",
    )
    config_parser.set_defaults(
        func=lambda args: migrate_config(
            args.config,
            output_path=args.output,
            dry_run=args.dry_run,
            backup=args.backup,
            no_backup=args.no_backup,
        )
    )

    # 'gx' subcommand
    gx_parser = migrate_subparsers.add_parser(
        "gx", help="Migrate from Great Expectations suite"
    )
    gx_parser.add_argument("suite", type=Path, help="Path to GX suite JSON file")
    gx_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=False,
        help="Output HeldToSpec YAML file path (required unless --preview is used)",
    )
    gx_parser.add_argument(
        "--preview",
        "--dry-run",
        dest="dry_run",
        action="store_true",
        help="Preview the generated configuration without saving to file",
    )
    gx_parser.set_defaults(
        func=lambda args: migrate_gx(args.suite, args.output, dry_run=args.dry_run)
    )


# `handle_migrate_command` lived here. Nothing called it: both subcommands are
# wired through `set_defaults(func=...)` above, and `cli/main.py` dispatches an
# explicit dict this name was never in. It had also drifted -- it ran
# `migrate_config` unconditionally, so `migrate gx` would have run the config
# migrator over a Great Expectations suite -- and it mapped any nonzero return
# to CONFIG_ERROR, which the live path does not. Removed rather than repaired.
