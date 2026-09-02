"""Plugin discovery and listing commands for HeldToSpec CLI.

This module provides commands to list and inspect registered plugins including:
- Metrics (from heldtospec.metrics entry points)
- Loaders (from heldtospec.loaders entry points)
- Outputs (from heldtospec.outputs entry points)
"""

import argparse
from importlib.metadata import EntryPoint
from typing import Any

from rich.console import Console
from rich.table import Table
from rich.text import Text

from ..errors import ExitCode
from ..ingest.loaders import list_supported_extensions
from ..ingest.loaders import load_plugins as load_loader_plugins
from ..metric_loader import discover_and_load_all_metrics
from ..output.registry import OutputRegistry
from ..plugin_contract import (
    PLUGIN_ENTRY_POINT_GROUPS,
    discover_entry_points,
)
from ..registry import get_all_metadata
from ..scopes.strategies import ALL_SCOPES, get_scope


def list_plugins(
    show_metrics: bool = True,
    show_loaders: bool = True,
    show_outputs: bool = True,
    show_scopes: bool = True,
    verbose: bool = False,
) -> int:
    """
    List all registered plugins.

    Args:
        show_metrics: Include metric plugins
        show_loaders: Include loader plugins
        show_outputs: Include output plugins
        show_scopes: Include scope plugins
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
                    # `heldtospec plugins` for everyone with a MarkupError.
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
            plugin_eps = _get_entry_points("heldtospec.loaders")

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

            plugin_eps = _get_entry_points("heldtospec.outputs")
            for output_type in sorted(available_outputs):
                target = OutputRegistry.get(output_type)
                if target.__module__.startswith("heldtospec.output."):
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

    # Scopes
    if show_scopes:
        # `heldtospec.scopes` is one of the six plugin entry-point groups, and
        # `register_scope` is public API, but this command listed metrics,
        # loaders and outputs only. Someone who wrote a custom scope had no way
        # to ask whether it had registered - the same gap that once hid `.json`
        # and `.yaml` from the loader list.
        available_scopes = sorted(ALL_SCOPES)
        if available_scopes:
            found_any = True
            table = Table(
                title="Registered Scopes",
                show_header=True,
                header_style="bold cyan",
            )
            table.add_column("Name", style="green")
            table.add_column("Source")

            plugin_eps = _get_entry_points("heldtospec.scopes")
            for scope_name in available_scopes:
                scope_cls = type(get_scope(scope_name))
                if scope_cls.__module__.startswith("heldtospec.scopes"):
                    source = "built-in"
                else:
                    source = "plugin"
                    for ep in plugin_eps:
                        if ep.name == scope_name:
                            source = f"plugin: {ep.group}"
                            break
                table.add_row(Text(str(scope_name)), Text(str(source)))

            console.print(table)
            console.print(f"\n[dim]Total: {len(available_scopes)} scopes[/dim]\n")

    if not found_any:
        console.print("[yellow]No plugins found.[/yellow]")
        console.print(
            "[dim]Make sure metrics are installed and discoverable via entry points.[/dim]"
        )

    # HeldToSpec advertises six plugin entry-point groups; this command renders
    # four. `heldtospec.hooks` and `heldtospec.ingest` have no section here and no
    # filter flag, so a user who installed one and came here to check it
    # loaded saw nothing and had no way to tell that from "not installed".
    # `plugins entrypoints` iterates all six and does show them.
    console.print(
        "[dim]Shows metrics, loaders, outputs and scopes. For "
        "heldtospec.hooks and heldtospec.ingest plugins, use "
        "`heldtospec plugins entrypoints`.[/dim]"
    )

    return 0


def list_entry_points() -> int:
    """
    List all discovered entry points for HeldToSpec plugin groups.

    Returns:
        Exit code (0 for success)
    """
    console = Console()
    table = Table(
        title="HeldToSpec Entry Points", show_header=True, header_style="bold cyan"
    )
    table.add_column("Group", style="yellow")
    table.add_column("Name", style="green")
    table.add_column("Value")

    total = 0
    for group in PLUGIN_ENTRY_POINT_GROUPS:
        eps = _get_entry_points(group)
        for ep in eps:
            table.add_row(group, ep.name, ep.value)
            total += 1

    if total > 0:
        console.print(table)
        console.print(f"\n[dim]Total: {total} entry points[/dim]")
    else:
        console.print("[yellow]No HeldToSpec entry points found.[/yellow]")
        console.print("[dim]Install plugins with entry points to see them here.[/dim]")

    return 0


def _get_entry_points(group: str) -> list[EntryPoint]:
    """Get compatible entry points in the runtime discovery order."""
    return [plugin.entry_point for plugin in discover_entry_points(group)]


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
        help="List registered plugins (metrics, loaders, outputs, scopes)",
        description="Discover and list all registered HeldToSpec plugins from entry points and built-in registries.",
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
        "--scopes",
        "-s",
        action="store_true",
        help="Show only scopes",
    )
    list_parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show additional details (parameters, etc.)",
    )

    def list_handler(args: argparse.Namespace) -> int:
        # If no filter specified, show all
        show_all = not (args.metrics or args.loaders or args.outputs or args.scopes)
        return list_plugins(
            show_metrics=args.metrics or show_all,
            show_loaders=args.loaders or show_all,
            show_outputs=args.outputs or show_all,
            show_scopes=args.scopes or show_all,
            verbose=args.verbose,
        )

    list_parser.set_defaults(func=list_handler)

    # plugins entrypoints
    ep_parser = plugins_subparsers.add_parser(
        "entrypoints",
        help="Show raw entry points",
        description="Display all discovered entry points for HeldToSpec plugin groups.",
    )

    def ep_handler(args: argparse.Namespace) -> int:
        return list_entry_points()

    ep_parser.set_defaults(func=ep_handler)

    # Default handler for just `heldtospec plugins` (no subcommand)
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
