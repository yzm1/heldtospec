"""Output formatting for Quivra results in multiple formats."""

import json
from enum import Enum
from pathlib import Path
from typing import Any, Iterator

import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq
from rich.console import Console
from rich.table import Table
from tabulate import tabulate

from ..errors import ConfigError
from ..log import logger
from ..metric_result import MetricResult
from ..registry import get_all_metadata

console = Console()


class OutputFormat(str, Enum):
    """Supported output formats for results."""

    MARKDOWN = "markdown"
    JSON = "json"
    CSV = "csv"
    PARQUET = "parquet"


def results_to_dataframe(results: list[dict[str, Any]]) -> pl.DataFrame:
    """Convert evaluator results to Polars DataFrame with proper serialization.

    Handles MetricResult objects and legacy dict results, serializing complex
    types (dict, list) to JSON strings for robust DataFrame creation.

    Args:
        results: List of result dicts from evaluator, may contain:
            - metric: str - metric name
            - column: str | None - column name if applicable
            - value: Any - metric value (can be MetricResult)
            - analysis_task: str - task name
            - other metadata fields

    Returns:
        DataFrame with columns: analysis_task, metric, column, value, and
        optionally details, error, plus any metadata fields.

    Examples:
        >>> from quivra.metric_result import MetricResult
        >>> results = [
        ...     {"metric": "row_count", "value": MetricResult(value=100),
        ...      "analysis_task": "task1", "column": None}
        ... ]
        >>> df = results_to_dataframe(results)
        >>> "value" in df.columns
        True
    """
    if not results:
        # Return empty DataFrame with expected schema
        return pl.DataFrame(
            schema={
                "analysis_task": pl.String,
                "metric": pl.String,
                "column": pl.String,
                "value": pl.String,
            }
        )

    processed_rows: list[dict[str, Any]] = []

    for result in results:
        row = result.copy()
        value = row.get("value")

        # If value is a MetricResult, extract its components
        if isinstance(value, MetricResult):
            metric_dict = value.to_output_row()
            row["value"] = metric_dict.get("value")

            # Add details and error if present
            if "details" in metric_dict:
                row["details"] = metric_dict["details"]
            if "error" in metric_dict:
                row["error"] = metric_dict["error"]
        else:
            # Legacy value - serialize complex types
            row["value"] = _serialize_value(value, result.get("metric", "unknown"))

        processed_rows.append(row)

    # Create DataFrame
    df = pl.DataFrame(processed_rows)

    # Ensure proper column ordering if all columns exist
    desired_order = ["analysis_task", "metric", "column", "value"]
    optional_cols = ["details", "error"]

    # Build final column order
    columns_order = []
    for col in desired_order:
        if col in df.columns:
            columns_order.append(col)

    # Add optional columns
    for col in optional_cols:
        if col in df.columns:
            columns_order.append(col)

    # Add remaining metadata columns
    for col in df.columns:
        if col not in columns_order:
            columns_order.append(col)

    return df.select(columns_order)


def _serialize_value(value: Any, metric_name: str) -> Any:
    """Serialize complex values for DataFrame storage.

    Args:
        value: Value to serialize
        metric_name: Name of metric (for logging)

    Returns:
        Serialized value: JSON string for dict/list, str() for other complex types,
        or the value itself for scalars
    """
    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value)
        except TypeError as e:
            logger.warning(
                f"Metric '{metric_name}' produced a complex type that could not be "
                f"JSON serialized: {e}. Storing as string representation."
            )
            return str(value)
    elif not isinstance(value, (str, int, float, bool, type(None))):
        logger.warning(
            f"Metric '{metric_name}' produced a non-scalar type: {type(value)}. "
            f"Storing as string representation."
        )
        return str(value)
    return value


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

def stream_results_to_parquet(
    results_iterator: Iterator[dict[str, Any]],
    output_path: str | Path,
    batch_size: int = 1000,
) -> None:
    """Stream results to a Parquet file in batches.

    This allows writing large result sets without holding everything in memory.

    Args:
        results_iterator: Iterator yielding result dictionaries
        output_path: Path to write the Parquet file
        batch_size: Number of results to accumulate before writing a row group
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    writer = None
    batch = []

    try:
        for result in results_iterator:
            batch.append(result)
            if len(batch) >= batch_size:
                df = results_to_dataframe(batch)
                table = df.to_arrow()

                if writer is None:
                    writer = pq.ParquetWriter(output_path, table.schema)

                # Ensure schema consistency
                if writer and table.schema != writer.schema:
                    try:
                        table = table.cast(writer.schema)
                    except Exception as e:
                        logger.warning(f"Schema mismatch in batch, attempting cast failed: {e}")

                if writer:
                    writer.write_table(table)

                batch = []

        # Write remaining
        if batch:
            df = results_to_dataframe(batch)
            table = df.to_arrow()
            if writer is None:
                writer = pq.ParquetWriter(output_path, table.schema)

            if writer and table.schema != writer.schema:
                try:
                    table = table.cast(writer.schema)
                except Exception:
                    pass

            if writer:
                writer.write_table(table)

    finally:
        if writer:
            writer.close()
            console.print(f"[green]✓ Results streamed to {output_path}[/green]")
        elif not output_path.exists() and not batch:
            # If no results were yielded and no batch was processed
            console.print("[yellow]No results to stream.[/yellow]")
