import gzip
import json
import logging
import sys
from pathlib import Path
from typing import Any, Literal

import requests
from rich.console import Console
from rich.table import Table
from rich.text import Text

from ..api import ValidationResult
from ..errors import _redact_url, redact_url_in_message
from .base import OutputTarget, create_with_mode, resolve_file_mode
from .processing import results_with_status
from .registry import register_output


#: Rich falls back to 80 columns when stdout is not a terminal, which is
#: exactly the case in CI -- and at 80 the results table truncates the column
#: a reader most needs: `row_count` renders as `row_cou…`, `task_name` as
#: `task_na…`. A data-quality gate is read from CI logs more often than from a
#: terminal, so the fallback is the common path rather than the edge.
#:
#: 120 is the width this repository already chose for the two places that
#: write where no terminal can be asked: `cli/introspection.py` and the file
#: branch of the table output below. A real terminal is still measured; only
#: the guess changes.
def _console() -> Console:
    return Console(width=None if sys.stdout.isatty() else 120)


console = _console()
logger = logging.getLogger(__name__)


def _ok(message: str) -> Text:
    """A success line, safe to print.

    Two hazards, both reproduced. Interpolating a path or URL into a markup
    string sends it to Rich's parser - a path containing `[/green]` raised
    `MarkupError: closing tag '[/green]' at position 60 doesn't match any open
    tag`, *after* the file had been written. And the tick cannot be encoded to
    an ASCII stdout, which has to be decided *before* printing: Rich buffers,
    so a try/except around the print catches nothing and the next print raises.

    Print the result with `soft_wrap=True`. The message names a path, and at
    the fixed width used without a terminal Rich broke a long one mid-name
    (`r.json.` on one line, `gz` on the next), so the path a reader copied
    from a CI log named no file.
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


# Type aliases for compression options
ParquetCompression = Literal["zstd", "gzip", "snappy", "lz4", "brotli", "uncompressed"]
TextCompression = Literal["gzip", "none"]


def _write_compressed_text(
    path: Path,
    content: str,
    compression: TextCompression = "none",
    mode: int | None = None,
) -> None:
    """Write text content with optional gzip compression."""
    if compression == "gzip":
        # Ensure the file has .gz extension for clarity
        if not str(path).endswith(".gz"):
            path = Path(str(path) + ".gz")
        # After the rename, so the mode lands on the file actually written.
        create_with_mode(path, mode)
        with gzip.open(path, "wt", encoding="utf-8") as f:
            f.write(content)
    else:
        create_with_mode(path, mode)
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

    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        df = result.results
        output_path = config.get("path")
        indent = config.get("indent", 2)
        compression: TextCompression = config.get("compression", "none")

        envelope = config.get("envelope", bool(result.metadata))
        if envelope:
            json_str = result.to_json(indent=indent)
        else:
            # Preserve the CLI's row-list wire format. Pipeline-configured
            # outputs carry run metadata and default to the versioned public
            # result envelope above.
            json_str = json.dumps(df.to_dicts(), indent=indent, default=str)

        if output_path:
            p = Path(output_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            _write_compressed_text(p, json_str, compression, resolve_file_mode(config))
            display_path = (
                str(p) + ".gz"
                if compression == "gzip" and not str(p).endswith(".gz")
                else str(p)
            )
            console.print(_ok(f"Results written to {display_path}"), soft_wrap=True)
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

    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        df = results_with_status(result)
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
                _write_compressed_text(
                    p, csv_str, compression, resolve_file_mode(config)
                )
                display_path = str(p) + ".gz" if not str(p).endswith(".gz") else str(p)
                console.print(_ok(f"Results written to {display_path}"), soft_wrap=True)
            else:
                # Use sink_csv for better memory management (streaming write)
                create_with_mode(p, resolve_file_mode(config))
                df.lazy().sink_csv(
                    p, include_header=include_header, separator=separator
                )
                console.print(_ok(f"Results written to {output_path}"), soft_wrap=True)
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

    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        df = results_with_status(result)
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
        create_with_mode(p, resolve_file_mode(config))
        df.lazy().sink_parquet(p, **kwargs)
        console.print(
            _ok(f"Results written to {output_path} (compression: {compression})"),
            soft_wrap=True,
        )


@register_output("stdout")
class StdoutOutput(OutputTarget):
    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        # The console table keeps the plain frame. It is the one output that
        # already reports a violation twice by other means - an ERROR line
        # naming it, and the exit code - so it never had the gap the written
        # artifacts had. A terminal table is a fixed width: the extra column
        # takes that width from the others, and `row_count` started rendering
        # as `row_cou…`. Truncating what the user came to read, to repeat
        # something already on screen, is a poor trade.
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
        # Say in the title when only part of the data was read. A sampled run
        # printed this table exactly like a full one - `row_count 100.0` over a
        # 10,005-row file, with a clean exit and nothing to suggest the gate had
        # seen 1% of it. Finding 453 put the fact in the JSON envelope; a person
        # reading the terminal never opens that.
        sampling = (getattr(result, "metadata", None) or {}).get("sampling")
        title = "Validation Results"
        if sampling:
            run = sampling.get("run") or {}
            if run:
                title += f" (SAMPLED: {run.get('strategy')}, {run.get('size')} rows)"
            else:
                sampled_sources = ", ".join(sorted(sampling.get("sources") or {}))
                title += f" (SAMPLED sources: {sampled_sources})"
        table = Table(title=Text(title))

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

        # `--out` is documented as "Output file path", and `cli/output.py`
        # passes it here for every format including this one - but this plugin
        # dropped it, so `heldtospec -c c.yaml --out report.txt` printed to the
        # terminal, wrote nothing, and exited 0. In CI that is a missing
        # artifact under a green build.
        #
        # Rendered without colour and to a fixed width, because the file has no
        # terminal to ask: ANSI escapes and a width borrowed from whatever
        # happened to run it are not what belongs in a saved report.
        destination = config.get("path")
        if destination:
            path = Path(destination)
            path.parent.mkdir(parents=True, exist_ok=True)
            create_with_mode(path, resolve_file_mode(config))
            with path.open("w", encoding="utf-8") as handle:
                Console(file=handle, width=120, no_color=True).print(table)
            console.print(_ok(f"Results written to {path}"), soft_wrap=True)
            return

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

    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        url = config.get("url")
        if not url:
            raise ValueError("Webhook output requires 'url' in config")

        method = config.get("method", "POST").upper()
        headers = config.get("headers", {})
        timeout = config.get("timeout", 10)

        # Convert results to JSON-serializable list of dicts
        df = results_with_status(result)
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
            console.print(
                _ok(f"Results sent to webhook: {_redact_url(url)}"), soft_wrap=True
            )
        except Exception as e:
            # The exception text routinely embeds the URL, so it is redacted
            # too - and `exc_info=True` is dropped for the same reason: the
            # traceback carried the tokenised URL a third time.
            #
            # Replacing the whole URL is not enough. urllib3 splits it across
            # the message and prints only the path:
            #
            #   HTTPSConnectionPool(host='h', port=9): Max retries exceeded
            #   with url: /hook/<token>
            #
            # so the literal replace matched nothing and the token -- the
            # entire credential for a webhook -- survived into the log, and
            # into CI output that is public for most open-source projects.
            detail = redact_url_in_message(str(e), url)
            console.print(Text(f"\u2717 Failed to send webhook: {detail}", style="red"))
            logger.error("Webhook failed: %s", detail)
