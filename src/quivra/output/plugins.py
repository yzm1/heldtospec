import gzip
import json
import logging
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import polars as pl
import requests
from rich.console import Console
from rich.table import Table
from rich.text import Text

from .base import OutputTarget
from .registry import register_output

console = Console()
logger = logging.getLogger(__name__)


def _ok(message: str) -> Text:
    """A success line, safe to print.

    Two hazards, both reproduced. Interpolating a path or URL into a markup
    string sends it to Rich's parser - a path containing `[/green]` raised
    `MarkupError: closing tag '[/green]' at position 60 doesn't match any open
    tag`, *after* the file had been written. And the tick cannot be encoded to
    an ASCII stdout, which has to be decided *before* printing: Rich buffers,
    so a try/except around the print catches nothing and the next print raises.
    """
    tick = "\u2713 "
    try:
        tick.encode(getattr(console.file, "encoding", None) or "utf-8")
    except (UnicodeEncodeError, LookupError):
        tick = ""
    return Text(f"{tick}{message}", style="green")


def _glyphs() -> tuple[str, str]:
    """`("\u2713 ", "\u2717 ")`, or `("", "")` where stdout cannot encode them."""
    encoding = getattr(console.file, "encoding", None) or "utf-8"
    try:
        "\u2713\u2717".encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return "", ""
    return "\u2713 ", "\u2717 "


def _redact_url(url: str) -> str:
    """Keep the scheme and host; drop everything that might be a secret.

    A webhook URL is frequently *itself* the credential - a Slack endpoint is
    `https://hooks.slack.com/services/T.../B.../<token>` and anyone holding it
    can post. This module printed the whole thing on the **success** path of
    every run, so it landed in CI logs:

        Results sent to webhook: https://hooks.slack.com/services/T0/B0/XXXXsecretTOKENxxxx

    `errors._mask_credentials` does not help: it matches `user:pass@host` and
    `key=value`, and this secret is a path segment (IC-79).
    """
    try:
        parsed = urlsplit(url)
    except ValueError:
        return "<unparseable url>"
    if not parsed.scheme or not parsed.netloc:
        return "<redacted>"
    tail = "/..." if parsed.path.strip("/") or parsed.query else ""
    return f"{parsed.scheme}://{parsed.hostname or ''}{tail}"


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
            console.print(_ok(f"Results written to {display_path}"))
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
                console.print(_ok(f"Results written to {display_path}"))
            else:
                # Use sink_csv for better memory management (streaming write)
                if isinstance(df, pl.DataFrame):
                    df = df.lazy()
                df.sink_csv(p, include_header=include_header, separator=separator)
                console.print(_ok(f"Results written to {output_path}"))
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
            _ok(f"Results written to {output_path} (compression: {compression})")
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

        # Use rich table. Every header and cell is a `Text`, not a str: Rich
        # parses markup in any string it is handed, and both halves of these
        # rows are user data.
        #
        #   a column named `a[/b]c`   -> MarkupError: closing tag '[/b]' at
        #                                position 1 doesn't match any open tag
        #   a value `[bold red]X[/]`  -> rendered as styled `X`, tags consumed
        #
        # The first crashed the run (IC-52); the second is the quieter half -
        # data that silently restyles the table it appears in.
        table = Table(title="Validation Results")

        # Add columns with styling for passed column
        passed_col_idx = None
        for idx, col in enumerate(df.columns):
            if col == "passed":
                passed_col_idx = idx
                table.add_column(Text(str(col)), justify="center")
            else:
                table.add_column(Text(str(col)))

        # Add rows with colorized pass/fail
        # Limit rows if too many?
        max_rows = config.get("max_rows", 100)

        # Decided once, before any printing: an ASCII stdout cannot encode
        # these, and Rich buffers, so a try/except at print time is too late.
        pass_glyph, fail_glyph = _glyphs()

        for i, row in enumerate(df.iter_rows()):
            if i >= max_rows:
                table.add_row(*[Text("...")] * len(df.columns))
                break

            # Colorize the row based on passed status
            row_values: list[Text] = []
            for idx, val in enumerate(row):
                if idx == passed_col_idx and val is not None:
                    # Colorize pass/fail
                    if val is True or str(val).lower() == "true":
                        row_values.append(Text(f"{pass_glyph}PASS", style="green"))
                    elif val is False or str(val).lower() == "false":
                        row_values.append(Text(f"{fail_glyph}FAIL", style="red"))
                    else:
                        row_values.append(Text(str(val)))
                else:
                    row_values.append(Text(str(val) if val is not None else ""))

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
            console.print(_ok(f"Results sent to webhook: {_redact_url(url)}"))
        except Exception as e:
            # The exception text routinely embeds the full URL, so it is
            # redacted too - and `exc_info=True` is dropped for the same
            # reason: the traceback carried the tokenised URL a third time.
            detail = str(e).replace(url, _redact_url(url))
            console.print(Text(f"\u2717 Failed to send webhook: {detail}", style="red"))
            logger.error("Webhook failed: %s", detail)
