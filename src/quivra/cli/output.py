"""Output formatting for Quivra results in multiple formats."""

from enum import Enum
from pathlib import Path

import polars as pl
from rich.console import Console
from rich.table import Table
from tabulate import tabulate

from ..errors import ConfigError
from ..registry import get_all_metadata

console = Console()


class OutputFormat(str, Enum):
    """Supported output formats for results."""

    MARKDOWN = "markdown"
    JSON = "json"
    CSV = "csv"
    PARQUET = "parquet"


def output_results(
    results: pl.DataFrame,
    format: OutputFormat = OutputFormat.MARKDOWN,
    output_path: str | Path | None = None,
) -> None:
    """Write results in the specified format.

    Args:
        results: DataFrame containing metric results
        format: Output format (markdown, json, csv, parquet)
        output_path: Optional file path for output (required for parquet)

    Raises:
        ConfigError: If parquet format is used without output_path
    """
    if format == OutputFormat.MARKDOWN:
        _output_markdown(results)
    elif format == OutputFormat.JSON:
        _output_json(results, output_path)
    elif format == OutputFormat.CSV:
        _output_csv(results, output_path)
    elif format == OutputFormat.PARQUET:
        _output_parquet(results, output_path)
    else:
        raise ConfigError(f"Unsupported output format: {format}")


def _output_markdown(results: pl.DataFrame) -> None:
    """Output results as markdown table to stdout."""
    if results.is_empty():
        console.print("[yellow]No results to display.[/yellow]")
        return

    # Ensure 'analysis_task' column is first if it exists
    cols = results.columns
    if "analysis_task" in cols:
        ordered_cols = ["analysis_task"] + [c for c in cols if c != "analysis_task"]
        results = results.select(ordered_cols)

    # Use tabulate for pretty output - convert to dict for proper header display
    print(
        tabulate(
            results.to_dicts(),
            headers="keys",
            tablefmt="psql",
        )
    )


def _output_json(results: pl.DataFrame, output_path: str | Path | None = None) -> None:
    """Output results as JSON (row-oriented).

    Args:
        results: DataFrame to output
        output_path: Optional file path; if None, writes to stdout
    """
    import json

    # Convert to row-oriented JSON manually for better readability
    json_data = results.to_dicts()
    json_str = json.dumps(json_data, indent=2)

    if output_path:
        Path(output_path).write_text(json_str)
        console.print(f"[green]✓ Results written to {output_path}[/green]")
    else:
        print(json_str)


def _output_csv(results: pl.DataFrame, output_path: str | Path | None = None) -> None:
    """Output results as CSV.

    Args:
        results: DataFrame to output
        output_path: Optional file path; if None, writes to stdout
    """
    if output_path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        results.write_csv(output_path)
        console.print(f"[green]✓ Results written to {output_path}[/green]")
    else:
        # Write to stdout
        csv_str = results.write_csv()
        print(csv_str, end="")  # CSV already has trailing newline


def _output_parquet(results: pl.DataFrame, output_path: str | Path | None) -> None:
    """Output results as Parquet file.

    Args:
        results: DataFrame to output
        output_path: File path (required for parquet)

    Raises:
        ConfigError: If output_path is not provided
    """
    if not output_path:
        raise ConfigError(
            "Parquet output requires --out/-o path. "
            "Example: quivra -c config.yaml --format parquet -o results.parquet"
        )

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    results.write_parquet(output_path)
    console.print(f"[green]✓ Results written to {output_path}[/green]")


def format_metric_list(use_rich: bool = True) -> None:
    """Display available metrics in a formatted table.

    Args:
        use_rich: If True, use Rich library for styling; otherwise use tabulate

    Displays:
        Table with columns: Name, Category, Description, Returns, Capabilities
    """
    metadata_dict = get_all_metadata()

    if not metadata_dict:
        console.print("[yellow]No metrics registered.[/yellow]")
        return

    # Sort metrics by category, then name
    sorted_metrics = sorted(metadata_dict.items(), key=lambda x: (x[1].category, x[0]))

    if use_rich:
        _format_metric_list_rich(sorted_metrics)
    else:
        _format_metric_list_tabulate(sorted_metrics)


def _format_metric_list_rich(sorted_metrics: list[tuple[str, any]]) -> None:
    """Format metric list using Rich library for styled output."""
    table = Table(
        title="Available Metrics", show_header=True, header_style="bold magenta"
    )
    table.add_column("Name", style="cyan", no_wrap=True)
    table.add_column("Category", style="green")
    table.add_column("Description", style="white")
    table.add_column("Returns", style="yellow")
    table.add_column("Capabilities", style="blue")

    for name, metadata in sorted_metrics:
        # Format capabilities
        caps_str = "None"
        if metadata.capabilities:
            # Convert set to sorted list of capability names
            cap_names = sorted(
                [
                    str(cap.name) if hasattr(cap, "name") else str(cap)
                    for cap in metadata.capabilities
                ]
            )
            caps_str = ", ".join(cap_names)

        # Truncate description if too long
        desc = metadata.description or "No description"
        if len(desc) > 60:
            desc = desc[:57] + "..."

        table.add_row(name, metadata.category, desc, metadata.returns, caps_str)

    console.print(table)


def _format_metric_list_tabulate(sorted_metrics: list[tuple[str, any]]) -> None:
    """Format metric list using tabulate for simple table output."""
    data = []
    for name, metadata in sorted_metrics:
        # Format capabilities
        caps_str = "None"
        if metadata.capabilities:
            cap_names = sorted(
                [
                    str(cap.name) if hasattr(cap, "name") else str(cap)
                    for cap in metadata.capabilities
                ]
            )
            caps_str = ", ".join(cap_names)

        desc = metadata.description or "No description"
        if len(desc) > 60:
            desc = desc[:57] + "..."

        data.append((name, metadata.category, desc, metadata.returns, caps_str))

    print(
        "\n"
        + tabulate(
            data,
            headers=["Name", "Category", "Description", "Returns", "Capabilities"],
            tablefmt="grid",
        )
    )
