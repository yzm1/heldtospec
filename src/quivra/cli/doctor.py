import argparse
import importlib.metadata
import os
import platform
import sys
from pathlib import Path
from typing import Any, List, Tuple

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .. import __version__
from ..errors import ConfigError
from .config_loader import load_configs_from_paths


def get_installed_version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def check_dependencies(console: Console, quiet: bool = False):
    table = Table(title="Dependencies", box=None)
    table.add_column("Package", style="cyan")
    table.add_column("Type", style="magenta")
    table.add_column("Installed Version", style="green")
    table.add_column("Status", justify="center")

    core = [
        ("polars", "Core"),
        ("pydantic", "Core"),
        ("fsspec", "Core"),
        ("rich", "Core"),
        ("pyyaml", "Core"),
    ]

    optional = [
        ("openpyxl", "Excel"),
        ("lxml", "XML"),
        ("connectorx", "Database"),
        ("duckdb", "DuckDB"),
        ("deltalake", "Delta Lake"),
        ("pyiceberg", "Iceberg"),
        ("ijson", "Streaming"),
    ]

    issues_found = False

    for pkg, pkg_type in core + optional:
        installed_ver = get_installed_version(pkg)

        if pkg_type == "Core":
            status = "✅" if installed_ver else "❌"
            if not installed_ver:
                issues_found = True
        else:
            status = "✅" if installed_ver else "⚪"

        display_ver = installed_ver if installed_ver else "Not installed"
        style = "dim" if not installed_ver else None

        table.add_row(pkg, pkg_type, Text(display_ver, style=style), status)

    if not quiet or issues_found:
        console.print(table)
        console.print()


def check_environment(console: Console, quiet: bool = False):
    quivra_vars = [k for k in os.environ if k.startswith("QUIVRA_")]

    if not quivra_vars:
        if not quiet:
            console.print(
                Panel("No QUIVRA_* environment variables found.", title="Environment")
            )
            console.print()
        return

    table = Table(title="Environment Variables", box=None)
    table.add_column("Variable", style="cyan")
    table.add_column("Value", style="yellow")

    for var in sorted(quivra_vars):
        val = os.environ[var]
        if "SECRET" in var or "KEY" in var or "PASSWORD" in var or "TOKEN" in var:
            val = "********"
        table.add_row(var, val)

    if not quiet:
        console.print(table)
        console.print()


def check_config(console: Console, config_path: str | None, quiet: bool = False):
    if not config_path:
        if not quiet:
            console.print(
                Panel(
                    "No configuration file provided to validate.",
                    title="Configuration",
                    border_style="dim",
                )
            )
        return

    if not quiet:
        console.print(f"Validating configuration: [bold]{config_path}[/bold]")

    if not os.path.exists(config_path):
        console.print(f"[bold red]Error:[/bold red] File not found: {config_path}")
        return

    try:
        # We try to load the config which implicitly validates it
        config = load_configs_from_paths([Path(config_path)])

        if not quiet:
            console.print("[bold green]✅ Configuration is valid![/bold green]")

            # Print summary
            if hasattr(config, "datasets"):
                console.print(f"  • Datasets: {len(config.datasets)}")
            if hasattr(config, "checks"):
                console.print(f"  • Checks: {len(config.checks)}")

    except ConfigError as e:
        console.print(f"[bold red]❌ Configuration invalid:[/bold red] {e}")
    except Exception as e:
        console.print(f"[bold red]❌ Unexpected error loading config:[/bold red] {e}")


def run_doctor(config_path: str | None = None, quiet: bool = False):
    """Diagnose setup issues and environment configuration."""
    console = Console()

    if not quiet:
        console.print(f"[bold]Quivra Doctor[/bold] (v{__version__})")
        console.print(
            f"Python: {sys.version.split()[0]} ({platform.system()} {platform.machine()})"
        )
        console.print()

    check_dependencies(console, quiet=quiet)
    check_environment(console, quiet=quiet)
    check_config(console, config_path, quiet=quiet)


def register_doctor_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register the doctor command."""
    parser = subparsers.add_parser(
        "doctor", help="Diagnose environment and configuration issues."
    )
    parser.add_argument(
        "-c",
        "--config",
        help="Path to configuration file to validate.",
    )
