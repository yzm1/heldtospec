# src/heldtospec/cli/init.py
"""
Interactive configuration scaffolding for HeldToSpec.

Provides `heldtospec init` command that guides users through creating
a new validation configuration file interactively.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from ..errors import ExitCode

if TYPE_CHECKING:
    from argparse import Namespace

# Optional Rich import for better prompts
try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.prompt import Confirm, Prompt
    from rich.syntax import Syntax

    HAS_RICH = True
except ImportError:
    HAS_RICH = False


def register_init_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register the 'init' subcommand."""
    parser = subparsers.add_parser(
        "init",
        help="Interactive config scaffolding - create a new validation config",
        description="Guides you through creating a new HeldToSpec validation configuration file.",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default="heldtospec.yaml",
        help="Output file path for the generated config (default: heldtospec.yaml)",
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

    config: dict | None
    if args.non_interactive:
        config = _generate_template(args.template)
    else:
        try:
            config = _interactive_wizard()
        except _NoTerminal:
            print(
                "heldtospec init needs a terminal for its interactive wizard, and "
                "stdin is not one.\n"
                "Run it in a terminal, or use: heldtospec init --non-interactive "
                "[--template basic]",
                file=sys.stderr,
            )
            return int(ExitCode.CONFIG_ERROR)
        except EOFError:
            # Stdin looked like a terminal but was not one, or stopped being
            # one: a pipe that closes part-way through the wizard, or Windows'
            # NUL device, which reports itself as a TTY.
            print(
                "\nheldtospec init: input ended before the wizard finished.\n"
                "Without a terminal, use: heldtospec init --non-interactive "
                "[--template basic]",
                file=sys.stderr,
            )
            return int(ExitCode.CONFIG_ERROR)
        except KeyboardInterrupt:
            print("\nAborted.", file=sys.stderr)
            return int(ExitCode.CANCELLED)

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
            f"  2. Run [cyan]heldtospec -c {output_path}[/cyan] to execute validation"
        )
        console.print(
            f"  3. Run [cyan]heldtospec -c {output_path} --plan[/cyan] to preview"
        )
    else:
        print(f"\n✓ Config written to {output_path}")
        print("\nNext steps:")
        print(f"  1. Edit {output_path} to customize validation rules")
        print(f"  2. Run `heldtospec -c {output_path}` to execute validation")
        print(f"  3. Run `heldtospec -c {output_path} --plan` to preview")

    return 0


class _NoTerminal(RuntimeError):
    """The wizard was asked to run without a terminal to prompt on."""


def _interactive_wizard() -> dict | None:
    """Run the interactive configuration wizard.

    The terminal check lives here, with the code that needs one, rather than at
    the dispatch site above. `init` is the first command a new user runs, and
    frequently runs from a Dockerfile, a CI step or a script; the wizard then
    prompted into a closed stdin and the command died with an unhandled
    `EOFError` and a full Python traceback. That reads as a crash in the tool
    rather than "this command needs a terminal", and it buries
    `--non-interactive`, which already existed for exactly this case.
    """
    if not sys.stdin.isatty():
        raise _NoTerminal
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
            "[bold blue]HeldToSpec Config Generator[/bold blue]\n\n"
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
            "[dim]Common metrics: row_count, column_null_percentage, "
            "column_uniqueness_percentage, column_min, column_max, column_mean[/dim]"
        )
        console.print(
            "[dim]Run 'heldtospec --list-metrics' to see all available metrics.[/dim]\n"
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
                    # Only these map onto ThresholdRule (min/max/eq); a
                    # strict > or a != cannot be expressed and would be
                    # silently dropped.
                    choices=[">=", "<=", "=="],
                    default=">=",
                )
                threshold = Prompt.ask("Value", default="0")
                threshold_val: float | int | str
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

        config = _build_config(sources, tasks, output_config)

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
    print("  HeldToSpec Config Generator")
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
                threshold_val: float | int | str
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

        config = _build_config(sources, tasks)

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


def _build_config(
    sources: dict[str, dict],
    tasks: list[dict],
    output_config: dict | None = None,
) -> dict:
    """Turn the wizard's answers into a config heldtospec actually accepts.

    Both wizards collected `{name: {path: ...}}` sources and
    `{name, source, metric, column?, threshold?}` tasks, then emitted them
    verbatim under `sources:`/`tasks:`. That is not the config language:
    `sources` is a list of named data sources with `files`, the tasks key is
    `validate`, and a task names its input with `dataset`, its metrics with
    `checks`, and its limits in a `thresholds` mapping. Every config the
    wizards produced was rejected with

        sources: Input should be a valid list
        tasks: unknown option 'tasks'

    Converting in one place keeps the two wizards from drifting apart, which
    is how they came to share the same mistake.
    """
    config: dict = {
        "sources": [
            {
                "name": name,
                "files": [{"alias": name, "path": spec.get("path", "")}],
            }
            for name, spec in sources.items()
        ],
        "validate": [],
    }

    for task in tasks:
        metric = task["metric"]
        column = task.get("column")
        entry: dict = {
            "name": task["name"],
            "dataset": task["source"],
            "scope": "each_column" if column else "table",
        }
        if column:
            entry["column_metrics"] = [{"cols": [column], "metrics": [metric]}]
        else:
            entry["checks"] = [metric]

        rule = _threshold_rule(task.get("threshold"))
        if rule:
            entry["thresholds"] = {metric: rule}

        config["validate"].append(entry)

    if output_config:
        config["outputs"] = [
            {
                "type": output_config.get("format", "json"),
                "path": output_config.get("path", "results.json"),
            }
        ]
    return config


def _threshold_rule(threshold: dict | None) -> dict | None:
    """Map a wizard operator onto a ThresholdRule field.

    Only `>=`, `<=` and `==` have equivalents (min/max/eq); the wizards no
    longer offer the others, since a strict `>` or a `!=` cannot be expressed
    and would have been silently dropped.
    """
    if not threshold:
        return None
    mapping = {">=": "min", "<=": "max", "==": "eq"}
    for operator, value in threshold.items():
        field = mapping.get(operator)
        if field:
            return {field: value}
    return None


def _generate_template(template_type: str) -> dict:
    """Generate a template configuration without interaction.

    These templates used to describe a config language heldtospec does not have:
    `sources` as a mapping rather than a list, a top-level `tasks` key instead
    of `validate`, `source`/`metric`/`threshold` instead of
    `dataset`/`checks`/`thresholds`, and metric names - `null_ratio`,
    `distinct_ratio`, `column_count`, `mean` - that are not in the registry.
    Every template therefore produced a config heldtospec refused to load:

        sources: Input should be a valid list
        tasks: unknown option 'tasks' (valid here: analysis_tasks, ...)

    `init` is the first command a new user runs, so it is the worst place for
    that. The templates below follow `examples/ex_ci_gates.yaml` and are
    checked by the test suite: each one must load, and its metric names must
    exist in the registry.
    """
    minimal: dict = {
        "sources": [
            {
                "name": "main",
                "files": [{"alias": "main", "path": "data/sample.csv"}],
            }
        ],
        "validate": [
            {
                "name": "check_row_count",
                "dataset": "main",
                "scope": "table",
                "checks": ["row_count"],
            }
        ],
    }
    if template_type == "minimal":
        return minimal

    if template_type == "basic":
        return {
            "sources": minimal["sources"],
            "validate": [
                {
                    "name": "quality_gate",
                    "dataset": "main",
                    "scope": "each_column",
                    "checks": [
                        "row_count",
                        "column_null_percentage",
                        "column_uniqueness_percentage",
                    ],
                    "thresholds": {
                        # No column may contain nulls.
                        "column_null_percentage": {"max": 0.0},
                    },
                }
            ],
        }

    # comprehensive
    return {
        "sources": minimal["sources"],
        "validate": [
            {
                "name": "table_shape",
                "dataset": "main",
                "scope": "table",
                "checks": ["row_count", "duplicate_row_count"],
                "thresholds": {
                    "row_count": {"min": 1},
                    "duplicate_row_count": {"max": 0},
                },
            },
            {
                "name": "column_quality",
                "dataset": "main",
                "scope": "each_column",
                "checks": [
                    "column_null_percentage",
                    "column_uniqueness_percentage",
                ],
                "thresholds": {
                    "column_null_percentage": {"max": 5.0},
                },
            },
        ],
        "outputs": [{"type": "json", "path": "results.json"}],
    }


def _format_config(config: dict) -> str:
    """Format config as YAML with header comments."""
    # The placeholder path is called out here because `yaml.dump` cannot carry
    # an inline comment onto the `path:` line it writes. Without this the file
    # invited a first run -- "Run with: heldtospec -c <this-file>" -- that exits 2
    # with "File not found: data/sample.csv", which reads as a broken tool
    # rather than a step not yet taken.
    header = """\
# HeldToSpec Validation Configuration
# Generated by: heldtospec init
# Documentation: https://github.com/yzm1/heldtospec
#
# First: point `path:` below at your data. It is a placeholder, and until you
# change it a run exits 2 with "File not found: data/sample.csv".
#
# Then run with: heldtospec -c <this-file>

"""
    yaml_str = yaml.dump(config, sort_keys=False, default_flow_style=False)
    return header + yaml_str
