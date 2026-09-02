from typing import Any

from rich.console import Console
from rich.table import Table
from rich.text import Text

from .. import registry
from ..capabilities import ScopeCapability
from ..config import AnalysisTask
from ..config.utils import get_all_metrics_from_task
from ..dry_run import PlanDiagnostic
from ..errors import ConfigError
from ..log import logger


def validate_metric_capabilities(
    task_config: AnalysisTask, strategy_capabilities: set[ScopeCapability]
) -> None:
    for metric_name, _ in get_all_metrics_from_task(task_config):
        try:
            # Capabilities live on the registry metadata, which is where
            # `@register(capabilities=...)` puts them. This used to read a
            # `requires_capabilities` attribute off the unwrapped callable -
            # an attribute `register()` never sets - so `required_caps` was
            # always None and every metric hit the `continue` below. The check
            # has therefore never rejected anything in production; only the
            # copy in validator.py, which no production code calls, read the
            # metadata and worked.
            # An unknown metric must still raise from here.
            #
            # validator.py deliberately swallows this case (Finding 47),
            # because `validate_analysis_task` runs a dedicated existence
            # check right beside it that reports the name with a "did you
            # mean ...?" suggestion. This path has no such companion: the old
            # code called `registry.metric(metric_name)`, which raises for an
            # unknown metric, and re-raised it - so this function was, by
            # accident, the only thing failing a config that named a metric
            # that does not exist. Swallowing it here silently weakened
            # validation, which tests/integration/test_junit_ci_integration.py
            # caught.
            metadata = registry.get_metric_metadata(metric_name)
            required_caps = metadata.capabilities if metadata else None

            if required_caps is None:
                logger.debug(
                    f"Metric '{metric_name}' in task '{task_config.name}' no 'requires_capabilities'. Skipping."
                )  # Debug level
                continue
            if not isinstance(required_caps, set):
                logger.error(
                    f"Metric '{metric_name}' 'requires_capabilities' not a set. Type: {type(required_caps)}."
                )
                continue
            if not required_caps.issubset(strategy_capabilities):
                missing_caps = required_caps - strategy_capabilities
                # Sorted for reproducibility: set iteration order varies
                # between processes.
                raise ConfigError(
                    f"Task '{task_config.name}': Metric '{metric_name}' needs "
                    f"{sorted(str(c) for c in required_caps)}, "
                    f"not fully provided by scope '{task_config.scope}' "
                    f"(provides {sorted(str(c) for c in strategy_capabilities)}). "
                    f"Missing: {sorted(str(c) for c in missing_caps)}."
                )
        except ConfigError as e:
            raise e
        except Exception as e:
            raise ConfigError(
                f"Error validating capabilities for metric '{metric_name}' in task '{task_config.name}': {e}"
            ) from e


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
