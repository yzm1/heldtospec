"""Rich error formatting for user-facing CLI errors."""

from dataclasses import dataclass
from difflib import get_close_matches
from typing import TYPE_CHECKING, Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

if TYPE_CHECKING:
    from quivra.evaluator import ThresholdViolation

console = Console(stderr=True)


@dataclass
class QuivraUserError:
    """User-facing error with helpful context and suggestions.

    Attributes:
        title: Short error title (e.g., "Metric Not Found")
        message: Detailed error message
        location: Optional location info (file path, config key, line number)
        suggestion: Optional suggestion for fixing the error
        available_options: Optional list of valid options to display
    """

    title: str
    message: str
    location: str | None = None
    suggestion: str | None = None
    available_options: list[str] | None = None


def print_error(error: QuivraUserError | str | Exception) -> None:
    """Print a formatted error panel to stderr using Rich.

    Args:
        error: QuivraUserError instance, string, or Exception
    """
    if isinstance(error, str):
        error = QuivraUserError(title="Error", message=error)
    elif isinstance(error, Exception):
        error = QuivraUserError(title=type(error).__name__, message=str(error))
    
    # Now error is guaranteed to be QuivraUserError
    lines = [error.message]

    if error.location:
        lines.append(f"\n[dim]Location: {error.location}[/dim]")

    if error.suggestion:
        lines.append(f"\n[cyan]💡 Did you mean: {error.suggestion}?[/cyan]")

    if error.available_options and len(error.available_options) <= 10:
        lines.append(
            f"\n[dim]Available options: {', '.join(error.available_options)}[/dim]"
        )
    elif error.available_options:
        lines.append(f"\n[dim]({len(error.available_options)} options available)[/dim]")

    console.print(
        Panel(
            "\n".join(lines),
            title=f"[red]❌ {error.title}[/red]",
            border_style="red",
        )
    )


def suggest_similar(typo: str, options: list[str], n: int = 3) -> str | None:
    """Find similar options for typo correction using fuzzy matching.

    Args:
        typo: The potentially misspelled string
        options: List of valid options to match against
        n: Maximum number of suggestions to consider

    Returns:
        Best matching suggestion or None if no good match found
    """
    if not options:
        return None
    matches = get_close_matches(typo, options, n=n, cutoff=0.6)
    return matches[0] if matches else None


def format_config_error(
    message: str,
    config_path: str | None = None,
    config_key: str | None = None,
    suggestion: str | None = None,
) -> QuivraUserError:
    """Helper to create a configuration error.

    Args:
        message: Error description
        config_path: Path to the config file
        config_key: Specific config key with the error
        suggestion: Optional suggestion for fixing

    Returns:
        QuivraUserError ready to be printed
    """
    location = None
    if config_path and config_key:
        location = f"{config_path} → {config_key}"
    elif config_path:
        location = config_path
    elif config_key:
        location = f"Config key: {config_key}"

    return QuivraUserError(
        title="Configuration Error",
        message=message,
        location=location,
        suggestion=suggestion,
    )


def format_metric_error(
    metric_name: str,
    message: str,
    available_metrics: list[str] | None = None,
) -> QuivraUserError:
    """Helper to create a metric-related error with suggestions.

    Args:
        metric_name: Name of the problematic metric
        message: Error description
        available_metrics: List of registered metrics for suggestions

    Returns:
        QuivraUserError with auto-generated suggestion if possible
    """
    suggestion = None
    if available_metrics:
        suggestion = suggest_similar(metric_name, available_metrics)

    return QuivraUserError(
        title="Metric Error",
        message=message,
        suggestion=suggestion,
        available_options=available_metrics if available_metrics else None,
    )


def format_data_error(
    message: str,
    data_source: str | None = None,
    suggestion: str | None = None,
) -> QuivraUserError:
    """Helper to create a data source error.

    Args:
        message: Error description
        data_source: Name of the problematic data source
        suggestion: Optional suggestion for fixing

    Returns:
        QuivraUserError ready to be printed
    """
    return QuivraUserError(
        title="Data Source Error",
        message=message,
        location=f"Data source: {data_source}" if data_source else None,
        suggestion=suggestion,
    )


def format_threshold_violation(violation: "ThresholdViolation") -> str:
    """Format a single threshold violation with clear comparison.

    Args:
        violation: ThresholdViolation instance with details

    Returns:
        Formatted string showing the violation with visual diff
    """
    column_info = f" in column '{violation.column}'" if violation.column else ""
    if violation.threshold_type == "max":
        comparison = f"{violation.value} > {violation.threshold} (max)"
        symbol = "↑"
        color = "red"
    else:  # min
        comparison = f"{violation.value} < {violation.threshold} (min)"
        symbol = "↓"
        color = "red"

    return f"[{color}]{symbol}[/{color}] Metric '[cyan]{violation.metric}[/cyan]'{column_info}: {comparison}"


def print_threshold_violations(violations: list["ThresholdViolation"]) -> None:
    """Print formatted threshold violations to stderr with a summary table.

    Args:
        violations: List of ThresholdViolation instances
    """
    if not violations:
        return

    console.print(
        f"\n[bold red]⚠️  {len(violations)} Threshold Violation(s) Detected[/bold red]"
    )

    # Create a table for violations
    table = Table(show_header=True, header_style="bold yellow", border_style="red")
    table.add_column("Metric", style="cyan", no_wrap=True)
    table.add_column("Column", style="white")
    table.add_column("Value", justify="right", style="bold")
    table.add_column("Limit", style="yellow")
    table.add_column("Type", style="dim")

    for v in violations:
        column_display = v.column if v.column else "—"
        limit_display = f"{v.threshold_type}={v.threshold}"

        # Color-code the value based on violation type
        if v.threshold_type == "max":
            value_display = f"[red]{v.value}[/red]"
            type_symbol = "↑ exceeds"
        else:  # min
            value_display = f"[red]{v.value}[/red]"
            type_symbol = "↓ below"

        table.add_row(
            v.metric,
            column_display,
            value_display,
            limit_display,
            type_symbol,
        )

    console.print(table)
    console.print(
        "[dim]💡 Tip: Review your thresholds in the config file or adjust your data quality expectations.[/dim]\n"
    )
