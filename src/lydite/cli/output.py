"""Output formatting for Lydite results in multiple formats."""

from enum import Enum
from pathlib import Path
from typing import Any, Iterator

import polars as pl
from rich.console import Console
from tabulate import tabulate

from ..api import ValidationResult
from ..errors import ConfigError

# Re-exported, not unused: cli/runner.py and the output tests import
# `results_to_dataframe` from this module. Listing it in ``__all__`` makes that
# public surface explicit to both readers and the F401 gate.
from ..output.processing import results_to_dataframe

__all__ = ["OutputFormat", "output_results", "results_to_dataframe"]

console = Console()


class OutputFormat(str, Enum):
    """Supported output formats for results."""

    TABLE = "table"
    MARKDOWN = "markdown"
    JSON = "json"
    CSV = "csv"
    PARQUET = "parquet"


def output_results(
    result: ValidationResult | pl.DataFrame,
    format: OutputFormat = OutputFormat.MARKDOWN,
    output_path: str | Path | None = None,
    *,
    record_action: bool = True,
) -> None:
    """Write results in the specified format.

    Args:
        result: Canonical validation result. A DataFrame is accepted for
            backward compatibility and wrapped as a successful result.
        format: Output format (markdown, json, csv, parquet)
        output_path: Optional file path for output (required for parquet)

    Raises:
        ConfigError: If parquet format is used without output_path
    """
    from ..output.registry import output_registry

    result_obj = (
        result
        if isinstance(result, ValidationResult)
        else ValidationResult.from_pipeline(result, exit_code=0)
    )
    results = result_obj.results
    action_name = f"output:{format.value}"
    action_details = {"path": str(output_path) if output_path else None}
    try:
        # `markdown` used to map to the `stdout` plugin, which renders a Rich
        # table - so `--format markdown` produced box-drawing characters.
        if format == OutputFormat.MARKDOWN:
            _write_markdown(results, output_path)
            if record_action:
                result_obj.record_action(
                    action_name, "success", required=True, details=action_details
                )
            return

        plugin_map = {
            OutputFormat.TABLE: "stdout",
            OutputFormat.JSON: "json",
            OutputFormat.CSV: "csv",
            OutputFormat.PARQUET: "parquet",
        }
        plugin_name = plugin_map.get(format)
        if not plugin_name:
            raise ConfigError(f"Unsupported output format: {format}")

        try:
            plugin_cls = output_registry.get(plugin_name)
        except KeyError as error:
            raise ConfigError(f"Output plugin '{plugin_name}' not found.") from error

        config: dict[str, Any] = {"envelope": False}
        if output_path:
            config["path"] = str(output_path)
        plugin = plugin_cls()
        plugin.write(result_obj, config)
        if record_action:
            result_obj.record_action(
                action_name, "success", required=True, details=action_details
            )
    except Exception as error:
        if record_action:
            result_obj.record_action(
                action_name,
                "failure",
                required=True,
                error=str(error),
                details=action_details,
            )
        if isinstance(error, ConfigError):
            raise
        raise ConfigError(f"Failed to write output: {error}") from error


def _write_markdown(results: pl.DataFrame, output_path: str | Path | None) -> None:
    """Render results as a GitHub-flavoured markdown table.

    `tabulate` was already imported here and is already a dependency; it was
    simply never used for the format named after it.
    """
    # Same column order and empty-result message as StdoutOutput, so choosing
    # a format changes the rendering and nothing else. The tests for both
    # behaviours already existed and caught this when the markdown path first
    # bypassed them.
    desired_order = [
        "task_name",
        "dataset",
        "metric",
        "column",
        "value",
        "passed",
    ]
    ordered = [c for c in desired_order if c in results.columns]
    ordered += [c for c in results.columns if c not in ordered]
    results = results.select(ordered)

    if results.is_empty():
        message = "No results."
        if output_path:
            Path(output_path).write_text(message + "\n", encoding="utf-8")
        else:
            print(message)
        return

    rendered = tabulate(
        results.rows(),
        headers=list(results.columns),
        tablefmt="github",
    )
    if output_path:
        Path(output_path).write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)


# `format_metric_list` and its two helpers lived here. Nothing called them -
# not src/, not tests/ - and they duplicated `print_available_metrics` in
# cli/introspection.py, which is what `--list-metrics` actually uses. Third
# dead duplicate of a live function found in this audit, after cli/formatting.py
# and validator.py's capability check. Removed rather than repaired: keeping
# two implementations of one thing is how they drift.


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
    df.lazy().sink_parquet(output_path)
