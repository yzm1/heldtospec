import gzip
import json
import logging
from pathlib import Path
from typing import Any, Literal

import polars as pl
import requests
from rich.console import Console
from rich.table import Table

from .base import OutputTarget
from .registry import register_output

console = Console()
logger = logging.getLogger(__name__)

# Type aliases for compression options
ParquetCompression = Literal["zstd", "gzip", "snappy", "lz4", "brotli", "uncompressed"]
TextCompression = Literal["gzip", "none"]


def _write_compressed_text(
    path: Path, content: str, compression: TextCompression = "none"
) -> None:
    """Write text content with optional gzip compression."""
    if compression == "gzip":
        # Ensure the file has .gz extension for clarity
        if not str(path).endswith(".gz"):
            path = Path(str(path) + ".gz")
        with gzip.open(path, "wt", encoding="utf-8") as f:
            f.write(content)
    else:
        path.write_text(content, encoding="utf-8")


@register_output("json")
class JsonOutput(OutputTarget):
    """
    Write results as JSON.

    Config options:
        path: Output file path (optional, prints to stdout if not specified)
        indent: JSON indentation level (default: 2)
        compression: "gzip" or "none" (default: "none")
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        # result is ValidationResult from quivra.api
        df = result.results
        output_path = config.get("path")
        indent = config.get("indent", 2)
        compression: TextCompression = config.get("compression", "none")

        # Convert to row-oriented JSON
        rows = df.to_dicts()

        # Include metadata if available (Task 21.8.3)
        if hasattr(result, "metadata") and result.metadata:
            json_data = {
                "metadata": result.metadata,
                "passed": getattr(result, "passed", None),
                "violations": getattr(result, "violations", []),
                "results": rows,
            }
        else:
            json_data = rows

        json_str = json.dumps(json_data, indent=indent, default=str)

        if output_path:
            p = Path(output_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            _write_compressed_text(p, json_str, compression)
            display_path = (
                str(p) + ".gz"
                if compression == "gzip" and not str(p).endswith(".gz")
                else str(p)
            )
            console.print(f"[green]✓ Results written to {display_path}[/green]")
        else:
            print(json_str)


@register_output("csv")
class CsvOutput(OutputTarget):
    """
    Write results as CSV.

    Config options:
        path: Output file path (optional, prints to stdout if not specified)
        compression: "gzip" or "none" (default: "none")
        include_header: Include header row (default: True)
        separator: Field separator (default: ",")
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        df = result.results
        output_path = config.get("path")
        compression: TextCompression = config.get("compression", "none")
        include_header = config.get("include_header", True)
        separator = config.get("separator", ",")

        if output_path:
            p = Path(output_path)
            p.parent.mkdir(parents=True, exist_ok=True)

            if compression == "gzip":
                # Write CSV to string then compress
                csv_str = df.write_csv(
                    file=None,
                    include_header=include_header,
                    separator=separator,
                )
                _write_compressed_text(p, csv_str, compression)
                display_path = str(p) + ".gz" if not str(p).endswith(".gz") else str(p)
                console.print(f"[green]✓ Results written to {display_path}[/green]")
            else:
                # Use sink_csv for better memory management (streaming write)
                if isinstance(df, pl.DataFrame):
                    df = df.lazy()
                df.sink_csv(p, include_header=include_header, separator=separator)
                console.print(f"[green]✓ Results written to {output_path}[/green]")
        else:
            print(df.write_csv(include_header=include_header, separator=separator))


@register_output("parquet")
class ParquetOutput(OutputTarget):
    """
    Write results as Parquet.

    Config options:
        path: Output file path (required)
        compression: "zstd" (default), "gzip", "snappy", "lz4", "brotli", or "uncompressed"
        compression_level: Compression level (optional, depends on algorithm)
            - gzip: 0-9 (default: 6)
            - brotli: 0-11 (default: 1)
            - zstd: 1-22 (default: 3)
        row_group_size: Number of rows per row group (optional)
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        df = result.results
        output_path = config.get("path")

        if not output_path:
            raise ValueError("Parquet output requires 'path' in config")

        compression: ParquetCompression = config.get("compression", "zstd")
        compression_level = config.get("compression_level")
        row_group_size = config.get("row_group_size")

        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)

        # Build kwargs for write_parquet
        kwargs: dict[str, Any] = {"compression": compression}
        if compression_level is not None:
            kwargs["compression_level"] = compression_level
        if row_group_size is not None:
            kwargs["row_group_size"] = row_group_size

        # Use sink_parquet for better memory management (streaming write)
        if isinstance(df, pl.DataFrame):
            df = df.lazy()

        df.sink_parquet(p, **kwargs)
        console.print(
            f"[green]✓ Results written to {output_path} (compression: {compression})[/green]"
        )


@register_output("stdout")
class StdoutOutput(OutputTarget):
    def write(self, result: Any, config: dict[str, Any]) -> None:
        df = result.results

        # Sort columns to put task_name, metric, column, value, passed first
        desired_order = ["task_name", "metric", "column", "value", "passed"]
        cols = df.columns
        new_order = []
        for c in desired_order:
            if c in cols:
                new_order.append(c)
        for c in cols:
            if c not in new_order:
                new_order.append(c)

        df = df.select(new_order)

        if df.is_empty():
            console.print("No results.")
            return

        # Use rich table
        table = Table(title="Validation Results")

        # Add columns with styling for passed column
        passed_col_idx = None
        for idx, col in enumerate(df.columns):
            if col == "passed":
                passed_col_idx = idx
                table.add_column(col, justify="center")
            else:
                table.add_column(col)

        # Add rows with colorized pass/fail
        # Limit rows if too many?
        max_rows = config.get("max_rows", 100)

        for i, row in enumerate(df.iter_rows()):
            if i >= max_rows:
                table.add_row(*["..."] * len(df.columns))
                break

            # Colorize the row based on passed status
            row_values = []
            for idx, val in enumerate(row):
                if idx == passed_col_idx and val is not None:
                    # Colorize pass/fail
                    if val is True or str(val).lower() == "true":
                        row_values.append("[green]✓ PASS[/green]")
                    elif val is False or str(val).lower() == "false":
                        row_values.append("[red]✗ FAIL[/red]")
                    else:
                        row_values.append(str(val))
                else:
                    row_values.append(str(val) if val is not None else "")

            table.add_row(*row_values)

        console.print(table)


@register_output("webhook")
class HttpOutput(OutputTarget):
    """
    Send results as JSON payload to an HTTP endpoint (webhook).

    Config options:
        url: The webhook URL (required)
        method: HTTP method (POST, PUT - default: POST)
        headers: Dictionary of headers (e.g. {Authorization: "Bearer ..."})
        timeout: Request timeout in seconds (default: 10)
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        url = config.get("url")
        if not url:
            raise ValueError("Webhook output requires 'url' in config")

        method = config.get("method", "POST").upper()
        headers = config.get("headers", {})
        timeout = config.get("timeout", 10)

        # Convert results to JSON-serializable list of dicts
        df = result.results
        data = {
            "metadata": getattr(result, "metadata", {}),
            "passed": getattr(result, "passed", False),
            "summary": {
                "total_rows": df.height,
                "violations": len(result.violations)
                if hasattr(result, "violations")
                else 0,
            },
            "results": df.to_dicts(),
        }

        try:
            response = requests.request(
                method, url, json=data, headers=headers, timeout=timeout
            )
            response.raise_for_status()
            console.print(f"[green]✓ Results sent to webhook: {url}[/green]")
        except Exception as e:
            console.print(f"[red]✗ Failed to send webhook: {e}[/red]")
            logger.error(f"Webhook failed: {e}", exc_info=True)

        console.print(table)
