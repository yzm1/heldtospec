from typing import Any

from rich.console import Console
from rich.table import Table
from rich.text import Text

from .. import registry
from ..dry_run import PlanDiagnostic
from ..log import logger


def print_execution_plan(plan: PlanDiagnostic) -> None:
    console = Console()
    console.print(
        f"\n[bold green]Execution Plan[/bold green] ({plan.metric_count} metrics to compute)"
    )

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("Step ID")
    table.add_column("Type")
    table.add_column("Description")
    table.add_column("Depends On")

    for step in plan.steps:
        deps = ", ".join(step.depends_on) if step.depends_on else "-"
        # Step descriptions are built from task and dataset names out of the
        # user's config, so brackets in them are ordinary. Interpolated as
        # markup they killed --plan outright:
        #   MarkupError: closing tag '[/b]' at position 14 ...
        table.add_row(
            Text(str(step.id)),
            Text(str(step.type)),
            Text(str(step.description)),
            Text(deps),
        )

    console.print(table)

    if not plan.valid:
        console.print(
            "\n[bold red]Plan is invalid due to validation errors.[/bold red]"
        )


def _format_parameters(schema: dict[str, Any] | None) -> str:
    """Format parameters schema for display.

    Args:
        schema: Parameter schema dictionary or None

    Returns:
        Formatted string describing parameters
    """
    if not schema:
        return "[dim]None[/dim]"

    params = []
    for name, spec in schema.items():
        required = spec.get("required", False)
        param_type = spec["type"].__name__
        if required:
            params.append(f"{name} ({param_type}, required)")
        else:
            default = spec.get("default", "?")
            params.append(f"{name} ({param_type}, default={default})")

    return ", ".join(params)


def print_available_metrics() -> None:
    """Print all registered metrics with rich formatting."""
    logger.info("Listing available metrics...")
    all_metadata = registry.get_all_metadata()

    if not all_metadata:
        console = Console()
        console.print("\n[yellow]No metrics registered.[/yellow]\n")
        return

    # Use a wider console width so column headers like "Capabilities" don't get
    # truncated in captured/non-interactive output. Use sys.stdout directly so
    # pytest's capsys capture works; Rich handles Windows console encoding natively.
    import sys

    console = Console(file=sys.stdout, width=120, highlight=False)
    console.print("\n[bold cyan]HeldToSpec Metrics[/bold cyan]")
    console.print("=" * 70)

    # Create a rich table
    table = Table(show_header=True, header_style="bold magenta", show_lines=True)
    table.add_column("Metric Name", style="cyan", no_wrap=True)
    table.add_column("Description", style="white")
    table.add_column("Parameters", style="yellow")
    table.add_column("Input", style="green", no_wrap=True)
    table.add_column("Capabilities", style="dim")

    # Sort metrics by name
    for name in sorted(all_metadata.keys()):
        metadata = all_metadata[name]
        # Use description from metadata (already has fallback logic in register decorator)
        description = metadata.description

        # Format parameter schema
        params_str = _format_parameters(metadata.parameters)

        # Get required capabilities
        req_caps = metadata.capabilities
        if req_caps and isinstance(req_caps, set):
            caps_str = ", ".join(sorted([str(c.name) for c in req_caps]))
        else:
            caps_str = "None"

        # `description` comes from `register(description=...)`, which is
        # public API - a plugin author writing "checks a[0] < b" crashed
        # `heldtospec --list-metrics` for everyone with a MarkupError.
        table.add_row(
            Text(name),
            Text(str(description)),
            params_str,
            metadata.input_mode.value,
            caps_str,
        )

    console.print(table)
    console.print(f"\n[dim]Total: {len(all_metadata)} metrics[/dim]\n")
