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
from ..registry import MetricMetadata, get_all_metadata

console = Console()


class OutputFormat(str, Enum):
    """Supported output formats for results."""

    TABLE = "table"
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
            - task_name: str - task name
            - other metadata fields

    Returns:
        DataFrame with columns: task_name, metric, column, value, and
        optionally details, error, plus any metadata fields.

    Examples:
        >>> from quivra.metric_result import MetricResult
        >>> results = [
        ...     {"metric": "row_count", "value": MetricResult(value=100),
        ...      "task_name": "task1", "column": None}
        ... ]
        >>> df = results_to_dataframe(results)
        >>> "value" in df.columns
        True
    """
    if not results:
        # Return empty DataFrame with expected schema
        return pl.DataFrame(
            schema={
                "task_name": pl.String,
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
    desired_order = ["task_name", "metric", "column", "value"]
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

    # Reorder DataFrame
    if columns_order:
        logger.debug(f"Reordering output columns to: {columns_order}")
        df = df.select(columns_order)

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
    from ..output.registry import output_registry

    # Map CLI format to plugin name
    plugin_map = {
        OutputFormat.TABLE: "stdout",
        OutputFormat.MARKDOWN: "stdout",
        OutputFormat.JSON: "json",
        OutputFormat.CSV: "csv",
        OutputFormat.PARQUET: "parquet",
    }

    plugin_name = plugin_map.get(format)
    if not plugin_name:
        raise ConfigError(f"Unsupported output format: {format}")

    try:
        plugin_cls = output_registry.get(plugin_name)
    except KeyError as e:
        raise ConfigError(f"Output plugin '{plugin_name}' not found.") from e

    plugin = plugin_cls()

    # Create config dict
    config = {}
    if output_path:
        config["path"] = str(output_path)

    # Wrap results to match OutputTarget protocol
    class ResultWrapper:
        def __init__(self, df):
            self.results = df

    result_obj = ResultWrapper(results)

    try:
        plugin.write(result_obj, config)
    except Exception as e:
        raise ConfigError(f"Failed to write output: {e}") from e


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
    sorted_metrics: list[tuple[str, MetricMetadata]] = sorted(
        metadata_dict.items(), key=lambda x: (x[1].category, x[0])
    )

    if use_rich:
        _format_metric_list_rich(sorted_metrics)
    else:
        _format_metric_list_tabulate(sorted_metrics)


def _format_metric_list_rich(sorted_metrics: list[tuple[str, MetricMetadata]]) -> None:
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


def _format_metric_list_tabulate(
    sorted_metrics: list[tuple[str, MetricMetadata]],
) -> None:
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
    results: Iterator[dict[str, Any]], output_path: str | Path
) -> None:
    """
    Stream metric results to a Parquet file.

    Accumulates results and writes them to a Parquet file.
    """
    # Collect all results
    data = list(results)
    if not data:
        return

    # Convert to DataFrame
    try:
        df = pl.DataFrame(data)
    except Exception:
        # Fallback: convert values to string if mixed types cause issues
        for row in data:
            row["value"] = str(row.get("value"))
        df = pl.DataFrame(data)

    # Ensure output directory exists
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    df.write_parquet(output_path)
