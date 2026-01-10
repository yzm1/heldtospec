# src/quivra/cli/init.py
"""
Interactive configuration scaffolding for Quivra.

Provides `quivra init` command that guides users through creating
a new validation configuration file interactively.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from argparse import Namespace

# Optional Rich import for better prompts
try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.prompt import Confirm, IntPrompt, Prompt
    from rich.syntax import Syntax

    HAS_RICH = True
except ImportError:
    HAS_RICH = False


def register_init_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register the 'init' subcommand."""
    parser = subparsers.add_parser(
        "init",
        help="Interactive config scaffolding - create a new validation config",
        description="Guides you through creating a new Quivra validation configuration file.",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default="quivra.yaml",
        help="Output file path for the generated config (default: quivra.yaml)",
    )
    parser.add_argument(
        "--non-interactive",
        "-n",
        action="store_true",
        help="Generate a minimal template without prompts",
    )
    parser.add_argument(
        "--template",
        "-t",
        choices=["minimal", "basic", "comprehensive"],
        default="basic",
        help="Template type for non-interactive mode (default: basic)",
    )


def handle_init_command(args: Namespace) -> int:
    """Handle the init command."""
    output_path = Path(args.output)

    # Check if file already exists
    if output_path.exists():
        if HAS_RICH:
            console = Console()
            if not Confirm.ask(
                f"[yellow]File '{output_path}' already exists. Overwrite?[/yellow]",
                default=False,
            ):
                console.print("[dim]Aborted.[/dim]")
                return 0
        else:
            response = input(f"File '{output_path}' already exists. Overwrite? [y/N]: ")
            if response.lower() not in ("y", "yes"):
                print("Aborted.")
                return 0

    if args.non_interactive:
        config = _generate_template(args.template)
    else:
        config = _interactive_wizard()

    if config is None:
        return 0  # User cancelled

    # Write output
    yaml_content = _format_config(config)
    output_path.write_text(yaml_content)

    if HAS_RICH:
        console = Console()
        console.print(
            f"\n[bold green]✓[/bold green] Config written to [cyan]{output_path}[/cyan]"
        )
        console.print("\n[dim]Next steps:[/dim]")
        console.print(
            f"  1. Edit [cyan]{output_path}[/cyan] to customize validation rules"
        )
        console.print(
            f"  2. Run [cyan]quivra validate {output_path}[/cyan] to execute validation"
        )
        console.print(
            f"  3. Run [cyan]quivra validate {output_path} --dry-run[/cyan] to preview"
        )
    else:
        print(f"\n✓ Config written to {output_path}")
        print("\nNext steps:")
        print(f"  1. Edit {output_path} to customize validation rules")
        print(f"  2. Run `quivra validate {output_path}` to execute validation")
        print(f"  3. Run `quivra validate {output_path} --dry-run` to preview")

    return 0


def _interactive_wizard() -> dict | None:
    """Run the interactive configuration wizard."""
    if HAS_RICH:
        return _rich_wizard()
    else:
        return _basic_wizard()


def _rich_wizard() -> dict | None:
    """Interactive wizard using Rich for styled prompts."""
    console = Console()

    console.print()
    console.print(
        Panel.fit(
            "[bold blue]Quivra Config Generator[/bold blue]\n\n"
            "This wizard will guide you through creating a validation configuration.\n"
            "Press Ctrl+C at any time to cancel.",
            border_style="blue",
        )
    )
    console.print()

    try:
        # Step 1: Data sources
        console.print("[bold]Step 1: Data Sources[/bold]")
        console.print("[dim]Define the data files you want to validate.[/dim]\n")

        sources: dict = {}
        source_count = 0

        while True:
            source_count += 1
            default_name = f"source_{source_count}" if source_count > 1 else "main"

            source_name = Prompt.ask(
                "Source name",
                default=default_name,
            )

            source_path = Prompt.ask(
                "File path (CSV, Parquet, JSON, etc.)",
                default="data/sample.csv",
            )

            sources[source_name] = {"path": source_path}

            if not Confirm.ask("Add another data source?", default=False):
                break

        console.print()

        # Step 2: Validation tasks
        console.print("[bold]Step 2: Validation Tasks[/bold]")
        console.print("[dim]Define what validations to perform.[/dim]\n")

        tasks: list = []
        task_count = 0

        # Suggest common metrics
        console.print(
            "[dim]Common metrics: row_count, null_ratio, distinct_count, min, max, mean[/dim]"
        )
        console.print(
            "[dim]Run 'quivra list-metrics' to see all available metrics.[/dim]\n"
        )

        while True:
            task_count += 1

            task_name = Prompt.ask(
                "Task name",
                default=f"check_{task_count}",
            )

            # Pick source
            source_options = list(sources.keys())
            if len(source_options) == 1:
                source = source_options[0]
            else:
                console.print(
                    f"[dim]Available sources: {', '.join(source_options)}[/dim]"
                )
                source = Prompt.ask(
                    "Source",
                    default=source_options[0],
                    choices=source_options,
                )

            metric = Prompt.ask(
                "Metric",
                default="row_count",
            )

            column = Prompt.ask(
                "Column (leave empty for whole-table metrics)",
                default="",
            )

            task: dict = {
                "name": task_name,
                "source": source,
                "metric": metric,
            }

            if column:
                task["column"] = column

            # Add threshold?
            if Confirm.ask("Add a threshold?", default=False):
                operator = Prompt.ask(
                    "Operator",
                    choices=[">=", "<=", ">", "<", "==", "!="],
                    default=">=",
                )
                threshold = Prompt.ask("Value", default="0")
                try:
                    threshold_val = float(threshold)
                    if threshold_val.is_integer():
                        threshold_val = int(threshold_val)
                except ValueError:
                    threshold_val = threshold

                task["threshold"] = {operator: threshold_val}

            tasks.append(task)

            if not Confirm.ask("Add another validation task?", default=True):
                break

        console.print()

        # Step 3: Optional settings
        console.print("[bold]Step 3: Configuration Options[/bold]\n")

        add_output = Confirm.ask("Add output configuration?", default=False)
        output_config = None
        if add_output:
            output_format = Prompt.ask(
                "Output format",
                choices=["json", "csv", "parquet"],
                default="json",
            )
            output_path = Prompt.ask(
                "Output path",
                default=f"results.{output_format}",
            )
            output_config = {
                "format": output_format,
                "path": output_path,
            }

        # Build config
        config = {
            "version": "1",
            "sources": sources,
            "tasks": tasks,
        }

        if output_config:
            config["output"] = output_config

        # Preview
        console.print()
        console.print("[bold]Preview:[/bold]")
        yaml_preview = yaml.dump(config, sort_keys=False, default_flow_style=False)
        console.print(Syntax(yaml_preview, "yaml", theme="monokai"))

        if not Confirm.ask("\nSave this configuration?", default=True):
            console.print("[dim]Cancelled.[/dim]")
            return None

        return config

    except KeyboardInterrupt:
        console.print("\n[dim]Cancelled.[/dim]")
        return None


def _basic_wizard() -> dict | None:
    """Fallback interactive wizard without Rich."""
    print()
    print("=" * 50)
    print("  Quivra Config Generator")
    print("=" * 50)
    print()
    print("This wizard will guide you through creating a validation configuration.")
    print("Press Ctrl+C at any time to cancel.")
    print()

    try:
        # Step 1: Data sources
        print("Step 1: Data Sources")
        print("-" * 30)

        sources: dict = {}
        source_count = 0

        while True:
            source_count += 1
            default_name = f"source_{source_count}" if source_count > 1 else "main"

            source_name = (
                input(f"Source name [{default_name}]: ").strip() or default_name
            )
            source_path = (
                input("File path [data/sample.csv]: ").strip() or "data/sample.csv"
            )

            sources[source_name] = {"path": source_path}

            another = input("Add another data source? [y/N]: ").strip().lower()
            if another not in ("y", "yes"):
                break

        print()

        # Step 2: Validation tasks
        print("Step 2: Validation Tasks")
        print("-" * 30)
        print("Common metrics: row_count, null_ratio, distinct_count, min, max, mean")
        print()

        tasks: list = []
        task_count = 0

        while True:
            task_count += 1

            task_name = (
                input(f"Task name [check_{task_count}]: ").strip()
                or f"check_{task_count}"
            )

            source_options = list(sources.keys())
            if len(source_options) == 1:
                source = source_options[0]
            else:
                print(f"Available sources: {', '.join(source_options)}")
                source = (
                    input(f"Source [{source_options[0]}]: ").strip()
                    or source_options[0]
                )

            metric = input("Metric [row_count]: ").strip() or "row_count"
            column = input("Column (leave empty for whole-table metrics): ").strip()

            task: dict = {
                "name": task_name,
                "source": source,
                "metric": metric,
            }

            if column:
                task["column"] = column

            add_threshold = input("Add a threshold? [y/N]: ").strip().lower()
            if add_threshold in ("y", "yes"):
                operator = input("Operator [>=]: ").strip() or ">="
                threshold = input("Value [0]: ").strip() or "0"
                try:
                    threshold_val = float(threshold)
                    if threshold_val.is_integer():
                        threshold_val = int(threshold_val)
                except ValueError:
                    threshold_val = threshold

                task["threshold"] = {operator: threshold_val}

            tasks.append(task)

            another = input("Add another validation task? [Y/n]: ").strip().lower()
            if another in ("n", "no"):
                break

        # Build config
        config = {
            "version": "1",
            "sources": sources,
            "tasks": tasks,
        }

        # Preview
        print()
        print("Preview:")
        print("-" * 30)
        print(yaml.dump(config, sort_keys=False))

        save = input("Save this configuration? [Y/n]: ").strip().lower()
        if save in ("n", "no"):
            print("Cancelled.")
            return None

        return config

    except KeyboardInterrupt:
        print("\nCancelled.")
        return None


def _generate_template(template_type: str) -> dict:
    """Generate a template configuration without interaction."""
    if template_type == "minimal":
        return {
            "version": "1",
            "sources": {
                "main": {"path": "data/sample.csv"},
            },
            "tasks": [
                {
                    "name": "check_row_count",
                    "source": "main",
                    "metric": "row_count",
                },
            ],
        }

    elif template_type == "basic":
        return {
            "version": "1",
            "sources": {
                "main": {
                    "path": "data/sample.csv",
                },
            },
            "tasks": [
                {
                    "name": "check_row_count",
                    "source": "main",
                    "metric": "row_count",
                    "threshold": {">=": 1},
                },
                {
                    "name": "check_completeness",
                    "source": "main",
                    "column": "id",
                    "metric": "null_ratio",
                    "threshold": {"<=": 0.0},
                },
                {
                    "name": "check_uniqueness",
                    "source": "main",
                    "column": "id",
                    "metric": "distinct_ratio",
                    "threshold": {"==": 1.0},
                },
            ],
        }

    else:  # comprehensive
        return {
            "version": "1",
            "sources": {
                "main": {
                    "path": "data/sample.csv",
                    "format": "csv",
                },
            },
            "tasks": [
                # Row count check
                {
                    "name": "check_row_count",
                    "source": "main",
                    "metric": "row_count",
                    "threshold": {">=": 1},
                    "description": "Ensure data is not empty",
                },
                # Schema checks
                {
                    "name": "check_columns_exist",
                    "source": "main",
                    "metric": "column_count",
                    "threshold": {">=": 1},
                },
                # Completeness checks
                {
                    "name": "check_id_not_null",
                    "source": "main",
                    "column": "id",
                    "metric": "null_ratio",
                    "threshold": {"<=": 0.0},
                    "description": "ID column should have no nulls",
                },
                # Uniqueness checks
                {
                    "name": "check_id_unique",
                    "source": "main",
                    "column": "id",
                    "metric": "distinct_ratio",
                    "threshold": {"==": 1.0},
                    "description": "ID column should be unique",
                },
                # Value range checks
                {
                    "name": "check_value_positive",
                    "source": "main",
                    "column": "value",
                    "metric": "min",
                    "threshold": {">=": 0},
                    "description": "Values should be non-negative",
                },
                # Statistics
                {
                    "name": "calculate_mean",
                    "source": "main",
                    "column": "value",
                    "metric": "mean",
                    "description": "Calculate average value (no threshold)",
                },
            ],
            "output": {
                "format": "json",
                "path": "results.json",
            },
            "settings": {
                "fail_fast": False,
                "parallel": True,
            },
        }


def _format_config(config: dict) -> str:
    """Format config as YAML with header comments."""
    header = """\
# Quivra Validation Configuration
# Generated by: quivra init
# Documentation: https://github.com/quivra/quivra
#
# Run with: quivra validate <this-file>

"""
    yaml_str = yaml.dump(config, sort_keys=False, default_flow_style=False)
    return header + yaml_str
