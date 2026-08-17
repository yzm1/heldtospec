"""Plugin discovery and listing commands for Quivra CLI.

This module provides commands to list and inspect registered plugins including:
- Metrics (from quivra.metrics entry points)
- Loaders (from quivra.loaders entry points)
- Outputs (from quivra.outputs entry points)
"""

import argparse
import sys
from importlib.metadata import distributions, entry_points
from typing import Any

from rich.console import Console
from rich.table import Table
from rich.text import Text

from ..errors import ExitCode
from ..ingest.loaders import list_supported_extensions
from ..ingest.loaders import load_plugins as load_loader_plugins
from ..log import logger
from ..metric_loader import discover_and_load_all_metrics
from ..output.registry import OutputRegistry
from ..registry import get_all_metadata


def list_plugins(
    show_metrics: bool = True,
    show_loaders: bool = True,
    show_outputs: bool = True,
    verbose: bool = False,
) -> int:
    """
    List all registered plugins.

    Args:
        show_metrics: Include metric plugins
        show_loaders: Include loader plugins
        show_outputs: Include output plugins
        verbose: Show additional details

    Returns:
        Exit code (0 for success)
    """
    console = Console()

    # Discover plugins
    discover_and_load_all_metrics()
    load_loader_plugins()
    OutputRegistry.load_plugins()

    found_any = False

    # Metrics
    if show_metrics:
        all_metadata = get_all_metadata()
        if all_metadata:
            found_any = True
            table = Table(
                title="Registered Metrics", show_header=True, header_style="bold cyan"
            )
            table.add_column("Name", style="green")
            table.add_column("Category", style="yellow")
            table.add_column("Description")
            if verbose:
                table.add_column("Parameters")

            for name, meta in sorted(all_metadata.items()):
                if verbose:
                    params = _format_params(meta.parameters) if meta.parameters else "-"
                    # Text, not markup: descriptions come from
                    # `register(description=...)`, which is public API, so a
                    # plugin author writing "checks a[0] < b" crashed
                    # `quivra plugins` for everyone with a MarkupError.
                    table.add_row(
                        Text(name),
                        Text(str(meta.category)),
                        Text(meta.description or "-"),
                        Text(str(params)),
                    )
                else:
                    table.add_row(
                        Text(name),
                        Text(str(meta.category)),
                        Text(meta.description or "-"),
                    )

            console.print(table)
            console.print(f"\n[dim]Total: {len(all_metadata)} metrics[/dim]\n")

    # Loaders
    if show_loaders:
        extensions = list_supported_extensions()
        if extensions:
            found_any = True
            table = Table(
                title="Registered File Loaders",
                show_header=True,
                header_style="bold cyan",
            )
            table.add_column("Extension", style="green")
            table.add_column("Source")

            # Try to identify source of each loader
            plugin_eps = _get_entry_points("quivra.loaders")

            for ext in sorted(extensions):
                source = "built-in"
                for ep in plugin_eps:
                    if ep.name == ext or ep.name == ext.lstrip("."):
                        source = f"plugin: {ep.group}"
                        break
                # Extensions and sources come from third-party entry points.
                table.add_row(Text(str(ext)), Text(str(source)))

            console.print(table)
            console.print(f"\n[dim]Total: {len(extensions)} loaders[/dim]\n")

    # Outputs
    if show_outputs:
        available_outputs = OutputRegistry.list_available()
        if available_outputs:
            found_any = True
            table = Table(
                title="Registered Output Targets",
                show_header=True,
                header_style="bold cyan",
            )
            table.add_column("Type", style="green")
            table.add_column("Source")

            plugin_eps = _get_entry_points("quivra.outputs")
            builtin_outputs = {"json", "yaml", "parquet", "csv", "junit", "html"}

            for output_type in sorted(available_outputs):
                if output_type in builtin_outputs:
                    source = "built-in"
                else:
                    source = "plugin"
                    for ep in plugin_eps:
                        if ep.name == output_type:
                            source = f"plugin: {ep.group}"
                            break
                table.add_row(Text(str(output_type)), Text(str(source)))

            console.print(table)
            console.print(
                f"\n[dim]Total: {len(available_outputs)} output types[/dim]\n"
            )

    if not found_any:
        console.print("[yellow]No plugins found.[/yellow]")
        console.print(
            "[dim]Make sure metrics are installed and discoverable via entry points.[/dim]"
        )

    return 0


def list_entry_points() -> int:
    """
    List all discovered entry points for Quivra plugin groups.

    Returns:
        Exit code (0 for success)
    """
    console = Console()
    groups = ["quivra.metrics", "quivra.loaders", "quivra.outputs", "quivra.ingest"]

    table = Table(
        title="Quivra Entry Points", show_header=True, header_style="bold cyan"
    )
    table.add_column("Group", style="yellow")
    table.add_column("Name", style="green")
    table.add_column("Value")

    total = 0
    for group in groups:
        eps = _get_entry_points(group)
        for ep in eps:
            table.add_row(group, ep.name, ep.value)
            total += 1

    if total > 0:
        console.print(table)
        console.print(f"\n[dim]Total: {total} entry points[/dim]")
    else:
        console.print("[yellow]No Quivra entry points found.[/yellow]")
        console.print("[dim]Install plugins with entry points to see them here.[/dim]")

    return 0


def _get_entry_points(group: str) -> list[Any]:
    """Get entry points for a group, compatible with Python 3.10+."""
    try:
        eps = entry_points(group=group)
        return list(eps)
    except TypeError:
        # Fallback for older API
        all_eps = entry_points()
        return list(all_eps.get(group, []))


def _format_params(params: dict[str, dict[str, Any]]) -> str:
    """Format parameters dict for display."""
    if not params:
        return "-"
    parts = []
    for name, spec in params.items():
        type_name = (
            spec.get("type", "any").__name__
            if hasattr(spec.get("type"), "__name__")
            else str(spec.get("type", "any"))
        )
        required = spec.get("required", False)
        if required:
            parts.append(f"{name}: {type_name} (required)")
        else:
            default = spec.get("default", "?")
            parts.append(f"{name}: {type_name} = {default}")
    return ", ".join(parts)


def register_plugins_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register the 'plugins' subcommand with the CLI."""
    parser = subparsers.add_parser(
        "plugins",
        help="List registered plugins (metrics, loaders, outputs)",
        description="Discover and list all registered Quivra plugins from entry points and built-in registries.",
    )

    # Sub-subcommands
    plugins_subparsers = parser.add_subparsers(
        dest="plugins_command", help="Plugin commands"
    )

    # plugins list
    list_parser = plugins_subparsers.add_parser(
        "list",
        help="List all registered plugins",
        description="Shows all registered metrics, file loaders, and output targets.",
    )
    list_parser.add_argument(
        "--metrics",
        "-m",
        action="store_true",
        help="Show only metrics",
    )
    list_parser.add_argument(
        "--loaders",
        "-l",
        action="store_true",
        help="Show only file loaders",
    )
    list_parser.add_argument(
        "--outputs",
        "-o",
        action="store_true",
        help="Show only output targets",
    )
    list_parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show additional details (parameters, etc.)",
    )

    def list_handler(args: argparse.Namespace) -> int:
        # If no filter specified, show all
        show_all = not (args.metrics or args.loaders or args.outputs)
        return list_plugins(
            show_metrics=args.metrics or show_all,
            show_loaders=args.loaders or show_all,
            show_outputs=args.outputs or show_all,
            verbose=args.verbose,
        )

    list_parser.set_defaults(func=list_handler)

    # plugins entrypoints
    ep_parser = plugins_subparsers.add_parser(
        "entrypoints",
        help="Show raw entry points",
        description="Display all discovered entry points for Quivra plugin groups.",
    )

    def ep_handler(args: argparse.Namespace) -> int:
        return list_entry_points()

    ep_parser.set_defaults(func=ep_handler)

    # Default handler for just `quivra plugins` (no subcommand)
    def default_handler(args: argparse.Namespace) -> int:
        if args.plugins_command is None:
            # Default to listing all
            return list_plugins(verbose=False)
        return 0

    parser.set_defaults(func=default_handler)


def handle_plugins_command(args: argparse.Namespace) -> ExitCode:
    if hasattr(args, "func"):
        ret = args.func(args)
        return ExitCode.SUCCESS if ret == 0 else ExitCode.CONFIG_ERROR
    # Fallback to default behavior if no func (e.g. no subcommand)
    ret = list_plugins(verbose=False)
    return ExitCode.SUCCESS if ret == 0 else ExitCode.CONFIG_ERROR
