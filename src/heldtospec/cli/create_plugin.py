"""Command to create a new HeldToSpec plugin project."""

import argparse
import keyword
import logging
import os
import shutil
from pathlib import Path
from typing import Any

from rich.console import Console

from heldtospec.cli.errors import redact_for_display

logger = logging.getLogger(__name__)


def handle_create_plugin_command(args: argparse.Namespace) -> int:
    """Handle the 'create-plugin' command."""
    return create_plugin(args.name, args.output_dir)


def _reject_plugin_name(plugin_name: str, package_name: str) -> str | None:
    """Return a reason the name is unusable, or None if it is fine.

    The name becomes both a directory and a Python package, so it has to be
    safe as a path component and importable as a module.
    """
    if not plugin_name or not plugin_name.strip():
        return "Plugin name must not be empty."

    if plugin_name != Path(plugin_name).name or plugin_name in (".", ".."):
        return (
            f"Plugin name '{plugin_name}' must be a plain name, not a path. "
            f"Use --output-dir to choose where it is created."
        )

    if not package_name.isidentifier():
        return (
            f"Plugin name '{plugin_name}' does not give a valid Python package "
            f"name ('{package_name}'). Use letters, digits, hyphens and "
            f"underscores, and do not start with a digit."
        )

    if keyword.iskeyword(package_name):
        return f"Plugin name '{plugin_name}' collides with the Python keyword '{package_name}'."

    return None


def create_plugin(plugin_name: str, output_dir: str | None = None) -> int:
    """
    Create a new HeldToSpec plugin project from template.

    Args:
        plugin_name: Name of the plugin package (e.g., 'heldtospec-my-plugin')
        output_dir: Directory where to create the plugin (default: current dir)

    Returns:
        Exit code (0 for success, 1 for error)
    """
    console = Console()

    # Package name: replace - with _
    package_name = plugin_name.replace("-", "_")

    # Both of these used to succeed and report success while producing
    # something unusable:
    #
    #   create-plugin "../escaped" -o .   wrote outside the -o directory
    #   create-plugin "my plugin.v2"      made src/my plugin.v2/, which can
    #                                     never be imported
    problem = _reject_plugin_name(plugin_name, package_name)
    if problem:
        console.print(f"[bold red]Error:[/bold red] {problem}")
        return 1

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
        # It should be installed with the package in src/heldtospec/cli/templates/plugin
        # We need to find the relative path from this file
        current_file = Path(__file__)
        template_dir = current_file.parent / "templates" / "plugin"

        if not template_dir.exists():
            console.print(
                f"[bold red]Error:[/bold red] Template directory not found at {template_dir}"
            )
            # Fallback for dev environment if not installed?
            # In dev, it might be in examples/plugin-template
            # But we copied it to src/heldtospec/cli/templates/plugin
            return 1

        # Copy template files
        shutil.copytree(template_dir, project_path)

        # Rename the package directory
        # Template has src/heldtospec_example_plugin
        src_dir = project_path / "src"
        old_pkg_dir = src_dir / "heldtospec_example_plugin"
        new_pkg_dir = src_dir / package_name

        if old_pkg_dir.exists():
            old_pkg_dir.rename(new_pkg_dir)
        else:
            console.print(
                "[yellow]Warning:[/yellow] Could not find source package directory in template."
            )

        # Rewrite the template's own name out of *every* generated file.
        #
        # Only pyproject.toml and README.md used to be rewritten, so the
        # generated project's own test suite still imported the template
        # package and failed to collect:
        #
        #   tests/test_metrics.py:7: import heldtospec_example_plugin.metrics
        #   ModuleNotFoundError: No module named 'heldtospec_example_plugin'
        #
        # Listing the files to rewrite is the same trap as listing formats or
        # commands elsewhere in this CLI: the list drifts as the template
        # grows. Walking the tree cannot.
        renamed_files = 0
        for path in sorted(project_path.rglob("*")):
            if not path.is_file():
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue  # binary or unreadable: leave it alone

            updated = content.replace("# HeldToSpec Example Plugin", f"# {plugin_name}")
            updated = updated.replace("heldtospec-example-plugin", plugin_name)
            updated = updated.replace("heldtospec_example_plugin", package_name)
            if updated != content:
                path.write_text(updated, encoding="utf-8")
                renamed_files += 1

        logger.debug("Rewrote template name in %d file(s)", renamed_files)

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

    except OSError as e:
        # An unwritable or missing output directory is the user's situation,
        # not a bug. `logger.exception` printed a shutil.copytree traceback
        # above a message that already read "Error creating plugin: [Errno 2]
        # No such file or directory: '/proc/nope'" -- everything the traceback
        # said, without inviting a bug report. The detail stays available at
        # debug level.
        console.print(
            f"[bold red]Error creating plugin:[/bold red] {redact_for_display(e)}"
        )
        logger.debug("Plugin creation failed", exc_info=True)
        return 1

    except Exception as e:
        console.print(
            f"[bold red]Error creating plugin:[/bold red] {redact_for_display(e)}"
        )
        logger.exception("Plugin creation failed")
        return 1


def register_create_plugin_commands(subparsers: Any) -> None:
    """Register 'create-plugin' command."""
    parser = subparsers.add_parser(
        "create-plugin",
        help="Create a new HeldToSpec plugin project from template",
        description="Generates a new plugin project structure with example metrics, loaders, and outputs.",
    )

    parser.add_argument(
        "name",
        type=str,
        help="Name of the plugin package (e.g., 'heldtospec-my-plugin')",
    )

    parser.add_argument(
        "--output-dir",
        "-o",
        type=str,
        help="Directory where to create the plugin (default: current dir)",
    )

    parser.set_defaults(func=handle_create_plugin_command)
