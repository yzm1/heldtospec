"""Rich error formatting for user-facing CLI errors."""

import logging
from dataclasses import dataclass
from difflib import get_close_matches
from typing import TYPE_CHECKING

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from heldtospec.errors import (
    DataIngestError,
    HeldToSpecError,
    OperationCancelledError,
    PluginError,
    TimeoutExpiredError,
)
from heldtospec.observability.types import LogFormat
from heldtospec.redaction import redact_text

if TYPE_CHECKING:
    from heldtospec.evaluator import ThresholdViolation

console = Console(stderr=True)
logger = logging.getLogger("heldtospec")

#: Whether text printed straight to the console is redacted. The logging
#: filter only sees log records; an error panel or a `console.print` of an
#: exception never becomes one, so a source URL such as
#: `https://user:pass@host/data.csv` reached stderr verbatim in the error
#: panel of every failed run. The CLI sets this from `--redact-secrets`.
_redact_display = True


def set_display_redaction(enabled: bool) -> None:
    """Apply `--redact-secrets` / `--no-redact-secrets` to console output."""
    global _redact_display
    _redact_display = enabled


def redact_for_display(value: object) -> str:
    """Return `str(value)` with credentials masked, unless redaction is off.

    Redact before rendering, never after: Rich wraps long lines inside a
    panel, so a URL can be split across two lines and no longer match.
    """
    text = str(value)
    return redact_text(text) if _redact_display else text


@dataclass
class HeldToSpecUserError:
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


def print_error(error: HeldToSpecUserError | str | Exception) -> None:
    """Print a formatted error panel to stderr using Rich.

    Args:
        error: HeldToSpecUserError instance, string, or Exception
    """
    if isinstance(error, str):
        error = HeldToSpecUserError(title="Error", message=error)
    elif isinstance(error, Exception):
        error = HeldToSpecUserError(title=type(error).__name__, message=str(error))

    # Built as a Text rather than a markup string. Every part below comes from
    # somewhere the user controls - `message` is usually `str(exception)`,
    # which quotes config keys and column names; `location` is a file path -
    # and interpolating those into markup meant the *error reporter itself*
    # died on ordinary input:
    #
    #   print_error(ConfigError("column a[/b]c is missing"))
    #   -> MarkupError: closing tag '[/b]' at position 8 ...
    #
    # A traceback about markup in place of the error the user needed to read.
    # Styling stays; only the interpolation changes.
    body = Text(redact_for_display(error.message))

    if error.location:
        body.append("\n\nLocation: ", style="dim")
        body.append(redact_for_display(error.location), style="dim")

    if error.suggestion:
        # Rendered verbatim. This used to hardcode "Did you mean: <s>?", which
        # only ever fitted one of the two things callers put here. Nine of the
        # ten suggestions in the codebase are instructions, so users got:
        #
        #   💡 Did you mean: Check YAML syntax and file encoding?
        #
        # The typo-correction phrasing now lives with the caller that knows it
        # is a typo correction (`format_metric_error`).
        body.append("\n\n💡 ", style="cyan")
        body.append(redact_for_display(error.suggestion), style="cyan")

    if error.available_options and len(error.available_options) <= 10:
        body.append("\n\nAvailable options: ", style="dim")
        body.append(", ".join(error.available_options), style="dim")
    elif error.available_options:
        body.append(
            f"\n\n({len(error.available_options)} options available)", style="dim"
        )

    title = Text("❌ ", style="red")
    title.append(error.title, style="red")

    console.print(Panel(body, title=title, border_style="red"))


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
) -> HeldToSpecUserError:
    """Helper to create a configuration error.

    Args:
        message: Error description
        config_path: Path to the config file
        config_key: Specific config key with the error
        suggestion: Optional suggestion for fixing

    Returns:
        HeldToSpecUserError ready to be printed
    """
    location = None
    if config_path and config_key:
        location = f"{config_path} → {config_key}"
    elif config_path:
        location = config_path
    elif config_key:
        location = f"Config key: {config_key}"

    return HeldToSpecUserError(
        title="Configuration Error",
        message=message,
        location=location,
        suggestion=suggestion,
    )


def format_metric_error(
    metric_name: str,
    message: str,
    available_metrics: list[str] | None = None,
) -> HeldToSpecUserError:
    """Helper to create a metric-related error with suggestions.

    Args:
        metric_name: Name of the problematic metric
        message: Error description
        available_metrics: List of registered metrics for suggestions

    Returns:
        HeldToSpecUserError with auto-generated suggestion if possible
    """
    suggestion = None
    if available_metrics:
        match = suggest_similar(metric_name, available_metrics)
        if match:
            suggestion = f"Did you mean '{match}'?"

    return HeldToSpecUserError(
        title="Metric Error",
        message=message,
        suggestion=suggestion,
        available_options=available_metrics if available_metrics else None,
    )


def format_data_error(
    message: str,
    data_source: str | None = None,
    suggestion: str | None = None,
) -> HeldToSpecUserError:
    """Helper to create a data source error.

    Args:
        message: Error description
        data_source: Name of the problematic data source
        suggestion: Optional suggestion for fixing

    Returns:
        HeldToSpecUserError ready to be printed
    """
    return HeldToSpecUserError(
        title="Data Source Error",
        message=message,
        location=f"Data source: {data_source}" if data_source else None,
        suggestion=suggestion,
    )


def format_threshold_violation(violation: "ThresholdViolation") -> Text:
    """Format a single threshold violation with clear comparison.

    Args:
        violation: ThresholdViolation instance with details

    Returns:
        A `rich.text.Text` showing the violation. Deliberately not a markup
        string: metric and column names come from config and data, so
        interpolating them raised MarkupError on a column called `a[/b]c`.
    """
    # An `else: # min` here printed every non-max type as "below", including
    # "eq" and - since a pluggable validator's failure carries the validator's
    # own name as `threshold_type` - an arbitrary name. A violation that says
    # "↓ below" about something that was never a lower bound is worse than one
    # that says nothing.
    if violation.threshold_type == "max":
        comparison = f"{violation.value} > {violation.threshold} (max)"
        symbol = "↑"
    elif violation.threshold_type == "min":
        comparison = f"{violation.value} < {violation.threshold} (min)"
        symbol = "↓"
    elif violation.threshold_type == "eq":
        comparison = f"{violation.value} != {violation.threshold} (eq)"
        symbol = "≠"
    else:
        comparison = f"{violation.value} failed {violation.threshold_type}"
        symbol = "✗"

    line = Text(symbol, style="red")
    line.append(" Metric '")
    line.append(str(violation.metric), style="cyan")
    line.append("'")
    if violation.column:
        line.append(" in column '")
        line.append(str(violation.column))
        line.append("'")
    line.append(f": {comparison}")
    # The validator's own explanation, when it wrote one. For a failure over a
    # non-numeric value this is the only part that carries any information.
    message = getattr(violation, "message", None)
    if message:
        line.append(f" - {message}", style="dim")
    return line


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
        type_symbol = {"max": "↑ exceeds", "min": "↓ below", "eq": "≠ differs"}.get(
            v.threshold_type, "✗ failed"
        )

        table.add_row(
            Text(str(v.metric)),
            Text(str(column_display)),
            Text(str(v.value), style="red"),
            Text(str(limit_display)),
            type_symbol,
        )

    console.print(table)
    console.print(
        "[dim]💡 Tip: Review your thresholds in the config file or adjust your data quality expectations.[/dim]\n"
    )


#: Panel title and advice per error kind, mirroring `_ERROR_EXIT_CODES`.
#:
#: `_exit_code_for` was already narrowed so that a cancelled run, an expired
#: timeout, a plugin failure and an unreadable file stop being reported as
#: "your config is broken". The panel the user actually reads was not: both
#: handlers called `format_config_error` unconditionally, so a missing data
#: file was titled "Configuration Error" while the process exited 2,
#: DATA_ERROR. The title contradicted the exit code for the same failure.
#:
#: The generic "Check your configuration file" went with it. For a missing
#: data file the message directly above already names the path and the
#: directory searched, so the hint added nothing and pointed at the wrong file.
_ERROR_PRESENTATION: tuple[tuple[type[HeldToSpecError], str, str], ...] = (
    (
        OperationCancelledError,
        "Cancelled",
        "Nothing was left running. Re-run when ready.",
    ),
    (
        TimeoutExpiredError,
        "Timeout",
        "Raise --timeout, or narrow the checks so the run fits inside it.",
    ),
    (
        PluginError,
        "Plugin Error",
        "Run `heldtospec plugins` to see what is registered.",
    ),
    (
        DataIngestError,
        "Data Source Error",
        "Check the path and that the file is readable.",
    ),
)


def presentation_for(error: HeldToSpecError) -> tuple[str, str]:
    """Title and advice matching the exit code this error will produce.

    An error carrying its own `guidance` -- advice specific to this failure
    rather than to its kind -- wins over the per-type default. That is the
    whole point of the channel: a missing file can say which directory it
    searched, which no generic hint about paths could.
    """
    title = "Configuration Error"
    suggestion = "Check your configuration file"
    for error_type, type_title, type_suggestion in _ERROR_PRESENTATION:
        if isinstance(error, error_type):
            title, suggestion = type_title, type_suggestion
            break
    return title, getattr(error, "guidance", None) or suggestion


def report_failed_run(
    error: HeldToSpecError, log_format: str, config_path: str | None = None
) -> None:
    """Report a run-ending error exactly once, in the form its reader wants.

    Both top-level handlers logged the error at CRITICAL and then printed a
    panel containing the same text, so every failure was stated twice on
    stderr -- eleven lines for one unknown config key, the cause named in two
    of them.

    The two are for different readers and only one is wanted at a time. Under
    `--log-format json` the record is the report and a Rich panel is noise in
    a structured stream; under text the panel is the report, carrying the
    title, the guidance and the available options that a single log line
    cannot.
    """
    if log_format == LogFormat.JSON.value:
        logger.critical("HeldToSpec Error: %s", error)
        return
    title, suggestion = presentation_for(error)
    print_error(
        HeldToSpecUserError(
            title=title,
            message=str(error),
            location=f"Config: {config_path}" if config_path else None,
            suggestion=suggestion,
        )
    )
