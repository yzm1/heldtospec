"""Command to create a new Quivra plugin project."""

import argparse
import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from rich.console import Console

logger = logging.getLogger(__name__)


def handle_create_plugin_command(args: argparse.Namespace) -> int:
    """Handle the 'create-plugin' command."""
    return create_plugin(args.name, args.output_dir)


def create_plugin(plugin_name: str, output_dir: str | None = None) -> int:
    """
    Create a new Quivra plugin project from template.

    Args:
        plugin_name: Name of the plugin package (e.g., 'quivra-my-plugin')
        output_dir: Directory where to create the plugin (default: current dir)

    Returns:
        Exit code (0 for success, 1 for error)
    """
    console = Console()

    # Normalize plugin name
    # Ensure it starts with quivra- or similar standard if desired,
    # but let's be flexible.
    # Package name: replace - with _
    package_name = plugin_name.replace("-", "_")

    # Determine output path
    base_path = Path(output_dir or os.getcwd())
    project_path = base_path / plugin_name

    if project_path.exists():
        console.print(
            f"[bold red]Error:[/bold red] Directory '{project_path}' already exists."
        )
        return 1

    console.print(f"[bold blue]Creating new plugin project:[/bold blue] {plugin_name}")
    console.print(f"[dim]Location: {project_path}[/dim]")

    try:
        # Locate template directory
        # It should be installed with the package in src/quivra/cli/templates/plugin
        # We need to find the relative path from this file
        current_file = Path(__file__)
        template_dir = current_file.parent / "templates" / "plugin"

        if not template_dir.exists():
            console.print(
                f"[bold red]Error:[/bold red] Template directory not found at {template_dir}"
            )
            # Fallback for dev environment if not installed?
            # In dev, it might be in examples/plugin-template
            # But we copied it to src/quivra/cli/templates/plugin
            return 1

        # Copy template files
        shutil.copytree(template_dir, project_path)

        # Rename the package directory
        # Template has src/quivra_example_plugin
        src_dir = project_path / "src"
        old_pkg_dir = src_dir / "quivra_example_plugin"
        new_pkg_dir = src_dir / package_name

        if old_pkg_dir.exists():
            old_pkg_dir.rename(new_pkg_dir)
        else:
            console.print(
                "[yellow]Warning:[/yellow] Could not find source package directory in template."
            )

        # Update pyproject.toml
        pyproject_path = project_path / "pyproject.toml"
        if pyproject_path.exists():
            content = pyproject_path.read_text()
            # Replace placeholders
            content = content.replace("quivra-example-plugin", plugin_name)
            content = content.replace("quivra_example_plugin", package_name)
            content = content.replace(
                'name = "Your Name"', 'name = "Your Name"'
            )  # No change, keep placeholder
            content = content.replace(
                'email = "your.email@example.com"', 'email = "your.email@example.com"'
            )  # Keep placeholder
            pyproject_path.write_text(content)

        # Update README.md
        readme_path = project_path / "README.md"
        if readme_path.exists():
            content = readme_path.read_text()
            content = content.replace("# Quivra Example Plugin", f"# {plugin_name}")
            content = content.replace("quivra-example-plugin", plugin_name)
            content = content.replace("quivra_example_plugin", package_name)
            readme_path.write_text(content)

        # Clean up cache files if copied
        for cache_dir in project_path.rglob("__pycache__"):
            shutil.rmtree(cache_dir)
        for cache_dir in project_path.rglob(".pytest_cache"):
            shutil.rmtree(cache_dir)

        console.print("[bold green]✓ Plugin project created successfully![/bold green]")
        console.print("\n[bold]Next steps:[/bold]")
        console.print(f"1. cd {plugin_name}")
        console.print("2. pip install -e .")
        console.print(
            "3. Edit [green]pyproject.toml[/green] to set author and description"
        )
        console.print(
            f"4. Add your metrics to [green]src/{package_name}/metrics.py[/green]"
        )

        return 0

    except Exception as e:
        console.print(f"[bold red]Error creating plugin:[/bold red] {e}")
        logger.exception("Plugin creation failed")
        return 1


def register_create_plugin_commands(subparsers: Any) -> None:
    """Register 'create-plugin' command."""
    parser = subparsers.add_parser(
        "create-plugin",
        help="Create a new Quivra plugin project from template",
        description="Generates a new plugin project structure with example metrics, loaders, and outputs.",
    )

    parser.add_argument(
        "name",
        type=str,
        help="Name of the plugin package (e.g., 'quivra-my-plugin')",
    )

    parser.add_argument(
        "--output-dir",
        "-o",
        type=str,
        help="Directory where to create the plugin (default: current dir)",
    )

    parser.set_defaults(func=handle_create_plugin_command)
