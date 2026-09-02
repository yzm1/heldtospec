# --- src/heldtospec/errors.py ---
"""
HeldToSpec exception hierarchy for granular error handling.

Exception classes are organized into functional categories:
- Configuration errors (ConfigError and subclasses)
- Data ingestion errors (DataIngestError and subclasses)
- Metric execution errors (MetricError and subclasses)
- Scope/view errors (ScopeError and subclasses)
- Output errors (OutputError and subclasses)
- Validation errors (ValidationError and subclasses)
- Plugin errors (PluginError and subclasses)
- Execution errors (ExecutionError and subclasses)
"""

from __future__ import annotations

from enum import IntEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path


class ExitCode(IntEnum):
    """Exit codes for the CLI following semantic conventions."""

    SUCCESS = 0  # All checks passed
    CONFIG_ERROR = 1  # Configuration invalid
    DATA_ERROR = 2  # Data loading failed
    THRESHOLD_VIOLATION = 3  # Quality thresholds exceeded
    METRIC_ERROR = 4  # Metric execution failed
    UNEXPECTED_ERROR = 5  # Unexpected internal error
    PARTIAL_SUCCESS = 6  # Execution completed, but some tasks failed (degradation mode)
    PLUGIN_ERROR = 7  # Plugin loading/registration failed
    TIMEOUT_ERROR = 8  # Operation timed out
    CANCELLED = 9  # Operation was cancelled by user/signal


# =============================================================================
# Base Exception
# =============================================================================


class HeldToSpecError(Exception):
    """Base class for all HeldToSpec‐specific exceptions.

    All HeldToSpec exceptions inherit from this base class, allowing callers
    to catch `HeldToSpecError` for any HeldToSpec-related failure.

    Attributes:
        message: Human-readable error description.
        details: Optional additional context (e.g., file path, metric name).
        cause: The original exception that caused this error, if any.
        guidance: Optional multi-line advice on how to fix this, deliberately
            *not* part of `str(self)`.

    `guidance` exists because an error propagating through several layers is
    logged by each of them, and anything folded into the message is repeated
    every time. A missing data file was reported four times across 28 lines of
    stderr, because the advice explaining where the path had been resolved
    travelled inside the message.

    What happened belongs in the message; what to do about it belongs here,
    and the CLI shows it once, in the panel, where `HeldToSpecUserError.suggestion`
    already carries exactly this kind of text.
    """

    def __init__(
        self,
        message: str,
        *,
        details: dict | None = None,
        cause: Exception | None = None,
        guidance: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}
        self.cause = cause
        self.guidance = guidance

    def __str__(self) -> str:
        base = self.message
        if self.details:
            detail_str = ", ".join(f"{k}={v!r}" for k, v in self.details.items())
            base = f"{base} ({detail_str})"
        if self.cause:
            base = f"{base} [caused by: {type(self.cause).__name__}: {self.cause}]"
        return base


# =============================================================================
# Configuration Errors
# =============================================================================


class ConfigError(HeldToSpecError):
    """Raised when the YAML config has issues or fails logical validation.

    This is the base class for all configuration-related errors.
    """

    def __init__(
        self,
        message: str,
        *,
        config_path: str | Path | None = None,
        field: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if config_path:
            details["config_path"] = str(config_path)
        if field:
            details["field"] = field
        super().__init__(message, details=details, **kwargs)


class ConfigParseError(ConfigError):
    """Raised when YAML parsing fails (syntax errors, invalid structure)."""

    def __init__(
        self,
        message: str,
        *,
        line: int | None = None,
        column: int | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if line is not None:
            details["line"] = line
        if column is not None:
            details["column"] = column
        super().__init__(message, details=details, **kwargs)


class ConfigValidationError(ConfigError):
    """Raised when config schema validation fails (missing/invalid fields)."""

    pass


class MetricNotFoundError(ConfigError):
    """Raised when a metric referenced in config doesn't exist in registry."""

    def __init__(self, metric_name: str, **kwargs: Any) -> None:
        super().__init__(
            f"Unknown metric: '{metric_name}'",
            details={"metric_name": metric_name, **kwargs.pop("details", {})},
            **kwargs,
        )
        self.metric_name = metric_name


class DataSourceNotFoundError(ConfigError):
    """Raised when a data source referenced in config doesn't exist."""

    def __init__(self, source_name: str, **kwargs: Any) -> None:
        super().__init__(
            f"Unknown data source: '{source_name}'",
            details={"source_name": source_name, **kwargs.pop("details", {})},
            **kwargs,
        )
        self.source_name = source_name


# =============================================================================
# Data Ingestion Errors
# =============================================================================


class DataIngestError(HeldToSpecError):
    """Raised when data ingestion from a file fails.

    This is the base class for all data loading errors.
    """

    def __init__(
        self,
        message: str,
        *,
        source: str | Path | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if source:
            details["source"] = str(source)
        super().__init__(message, details=details, **kwargs)


class FileNotFoundError_(DataIngestError, FileNotFoundError):
    """Raised when a data file cannot be found.

    Inherits from **both** hierarchies deliberately. `docs/LIBRARY_USAGE.md`
    gives `except heldtospec.HeldToSpecError` as the complete way to handle a run that
    could not proceed, but `ingest/core.py` raised the builtin
    `FileNotFoundError`, which is not one - so a caller following the documented
    pattern exactly got an uncaught exception the moment a source path was
    wrong.

    That was inert while the runner caught broadly and turned the failure into a
    result. Once validation moved ahead of execution and the error propagated
    out of `heldtospec.validate()`, it stopped being inert.

    Deriving from the builtin as well keeps every existing `except
    FileNotFoundError` working - including `validator.py`'s - so this widens what
    can be caught rather than moving it.

    Takes a full message like its siblings rather than a bare path. It used to
    format `f"File not found: {path}"` itself, which cannot carry the
    did-you-mean suggestions the ingest layer builds; nothing referenced the
    class, so the signature was free to change.
    """


class UnsupportedFormatError(DataIngestError):
    """Raised when the file format is not supported."""

    def __init__(
        self, path: str | Path, format_: str | None = None, **kwargs: Any
    ) -> None:
        fmt_info = f" (detected: {format_})" if format_ else ""
        super().__init__(
            f"Unsupported file format{fmt_info}: {path}",
            source=path,
            details={"format": format_, **kwargs.pop("details", {})},
            **kwargs,
        )


class RemoteSourceError(DataIngestError):
    """Raised when loading data from remote sources (S3, HTTP, etc.) fails.

    This is a more specific error for network/auth issues with remote sources.
    """

    def __init__(
        self,
        message: str,
        *,
        url: str | None = None,
        status_code: int | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if url:
            details["url"] = url
        if status_code is not None:
            details["status_code"] = status_code
        super().__init__(message, details=details, **kwargs)


class S3Error(RemoteSourceError):
    """Raised when S3 operations fail (credentials, bucket access, etc.)."""

    def __init__(
        self,
        message: str,
        *,
        bucket: str | None = None,
        key: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if bucket:
            details["bucket"] = bucket
        if key:
            details["key"] = key
        super().__init__(message, details=details, **kwargs)


class DatabaseConnectionError(DataIngestError):
    """Raised when database connection fails."""

    def __init__(
        self,
        message: str,
        *,
        connection_string: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if connection_string:
            # Mask credentials in connection string
            details["connection"] = _mask_credentials(connection_string)
        super().__init__(message, details=details, **kwargs)


class QueryExecutionError(DataIngestError):
    """Raised when SQL query execution fails."""

    def __init__(
        self,
        message: str,
        *,
        query: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if query:
            # Truncate long queries
            details["query"] = query[:200] + "..." if len(query) > 200 else query
        super().__init__(message, details=details, **kwargs)


class DataJoinError(HeldToSpecError):
    """Raised when a join operation fails (e.g., missing keys, Polars errors)."""

    def __init__(
        self,
        message: str,
        *,
        left_source: str | None = None,
        right_source: str | None = None,
        join_keys: list[str] | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if left_source:
            details["left_source"] = left_source
        if right_source:
            details["right_source"] = right_source
        if join_keys:
            details["join_keys"] = join_keys
        super().__init__(message, details=details, **kwargs)


class SchemaError(DataIngestError):
    """Raised when data schema doesn't match expected structure."""

    def __init__(
        self,
        message: str,
        *,
        expected_columns: list[str] | None = None,
        actual_columns: list[str] | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if expected_columns:
            details["expected_columns"] = expected_columns
        if actual_columns:
            details["actual_columns"] = actual_columns
        super().__init__(message, details=details, **kwargs)


# =============================================================================
# Metric Errors
# =============================================================================


class MetricError(HeldToSpecError):
    """Raised by the registry wrapper if a metric's execution fails.

    This is the base class for all metric execution errors.
    """

    def __init__(
        self,
        message: str,
        *,
        metric_name: str | None = None,
        column: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if metric_name:
            details["metric_name"] = metric_name
        if column:
            details["column"] = column
        super().__init__(message, details=details, **kwargs)


class MetricExecutionError(MetricError):
    """Raised when metric computation fails at runtime."""

    pass


class MetricTimeoutError(MetricError):
    """Raised when metric execution exceeds timeout."""

    def __init__(
        self,
        message: str,
        *,
        timeout_seconds: float | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if timeout_seconds is not None:
            details["timeout_seconds"] = timeout_seconds
        super().__init__(message, details=details, **kwargs)


class MetricParameterError(MetricError):
    """Raised when metric receives invalid parameters."""

    def __init__(
        self,
        message: str,
        *,
        parameter_name: str | None = None,
        parameter_value: object = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if parameter_name:
            details["parameter_name"] = parameter_name
        if parameter_value is not None:
            details["parameter_value"] = repr(parameter_value)
        super().__init__(message, details=details, **kwargs)


class ThresholdViolationError(MetricError):
    """Raised when a metric result violates configured thresholds."""

    def __init__(
        self,
        message: str,
        *,
        actual_value: float | None = None,
        threshold: float | None = None,
        operator: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if actual_value is not None:
            details["actual_value"] = actual_value
        if threshold is not None:
            details["threshold"] = threshold
        if operator:
            details["operator"] = operator
        super().__init__(message, details=details, **kwargs)


# =============================================================================
# Scope Errors
# =============================================================================


class ScopeError(HeldToSpecError):
    """Raised when generating a scope fails or encounters an issue.

    This is the base class for all scope/view related errors.
    """

    def __init__(
        self,
        message: str,
        *,
        scope_type: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if scope_type:
            details["scope_type"] = scope_type
        super().__init__(message, details=details, **kwargs)


class ScopeConfigError(ScopeError):
    """Raised when scope configuration is invalid."""

    pass


class ScopeIterationError(ScopeError):
    """Raised when scope iteration fails (e.g., invalid partition key)."""

    def __init__(
        self,
        message: str,
        *,
        partition_key: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if partition_key:
            details["partition_key"] = partition_key
        super().__init__(message, details=details, **kwargs)


class ViewError(ScopeError):
    """Raised when view creation or transformation fails."""

    pass


# =============================================================================
# Output Errors
# =============================================================================


class OutputError(HeldToSpecError):
    """Raised when output operations fail.

    This is the base class for all output-related errors.
    """

    def __init__(
        self,
        message: str,
        *,
        output_type: str | None = None,
        destination: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if output_type:
            details["output_type"] = output_type
        if destination:
            details["destination"] = destination
        super().__init__(message, details=details, **kwargs)


class OutputWriteError(OutputError):
    """Raised when writing output fails (file, S3, webhook, etc.)."""

    pass


class OutputSerializationError(OutputError):
    """Raised when serializing results for output fails."""

    pass


# =============================================================================
# Plugin Errors
# =============================================================================


class PluginError(HeldToSpecError):
    """Raised when plugin operations fail.

    This is the base class for all plugin-related errors.
    """

    def __init__(
        self,
        message: str,
        *,
        plugin_name: str | None = None,
        entry_point: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if plugin_name:
            details["plugin_name"] = plugin_name
        if entry_point:
            details["entry_point"] = entry_point
        super().__init__(message, details=details, **kwargs)


class PluginLoadError(PluginError):
    """Raised when a plugin fails to load."""

    pass


class PluginRegistrationError(PluginError):
    """Raised when a plugin fails to register with the registry."""

    pass


class PluginCompatibilityError(PluginError):
    """Raised when a plugin is incompatible with current HeldToSpec version."""

    def __init__(
        self,
        message: str,
        *,
        required_version: str | None = None,
        current_version: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if required_version:
            details["required_version"] = required_version
        if current_version:
            details["current_version"] = current_version
        super().__init__(message, details=details, **kwargs)


# =============================================================================
# Execution Errors
# =============================================================================


class ExecutionError(HeldToSpecError):
    """Raised for pipeline execution failures.

    This is the base class for all execution-related errors.
    """

    pass


class TimeoutExpiredError(ExecutionError):
    """Raised when an operation times out."""

    def __init__(
        self,
        message: str = "Operation timed out",
        *,
        seconds: float | None = None,
        operation: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if seconds is not None:
            details["timeout_seconds"] = seconds
        if operation:
            details["operation"] = operation
        super().__init__(message, details=details, **kwargs)


class OperationCancelledError(ExecutionError):
    """Raised when an operation is cancelled by user or signal.

    The message defaults because cancellation has an obvious one and callers
    routinely raise it bare. `heldtospec.cancellation.token` used to define a
    separate class of the same name that allowed `OperationCancelledError()`;
    that duplicate is gone, and this keeps the call form working.
    """

    def __init__(self, message: str = "Operation was cancelled", **kwargs: Any) -> None:
        super().__init__(message, **kwargs)


class RetryExhaustedError(ExecutionError):
    """Raised when all retry attempts have been exhausted."""

    def __init__(
        self,
        message: str,
        *,
        attempts: int | None = None,
        last_error: Exception | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if attempts is not None:
            details["attempts"] = attempts
        super().__init__(message, details=details, cause=last_error, **kwargs)


class ResourceExhaustedError(ExecutionError):
    """Raised when system resources (memory, file handles) are exhausted."""

    def __init__(
        self,
        message: str,
        *,
        resource_type: str | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if resource_type:
            details["resource_type"] = resource_type
        super().__init__(message, details=details, **kwargs)


# =============================================================================
# Validation Errors
# =============================================================================


class ValidationError(HeldToSpecError):
    """Raised for data validation failures.

    This is the base class for all validation-related errors.
    """

    def __init__(
        self,
        message: str,
        *,
        failed_checks: int | None = None,
        total_checks: int | None = None,
        **kwargs: Any,
    ) -> None:
        details = kwargs.pop("details", {})
        if failed_checks is not None:
            details["failed_checks"] = failed_checks
        if total_checks is not None:
            details["total_checks"] = total_checks
        super().__init__(message, details=details, **kwargs)


# =============================================================================
# Builder Errors
# =============================================================================


class BuilderError(HeldToSpecError):
    """Raised for errors specific to the interactive config builder."""

    pass


# =============================================================================
# Utility Functions
# =============================================================================


#: key=value credential names masked by :func:`_mask_credentials`.
#: `AccountKey` and `SharedAccessKey` matter because heldtospec ships an Azure
#: extra, and Azure storage connection strings carry the secret in exactly
#: that form. `token`/`api_key`/`apikey` are the common forms for everything
#: else. Matched case-insensitively.
_CREDENTIAL_KEYS = (
    "password",
    "pwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "access_key",
    "accesskey",
    "accountkey",
    "sharedaccesskey",
    "auth",
)


def _redact_url(url: str) -> str:
    """Keep a URL's scheme and host; drop everything that might be a secret.

    Distinct from `_mask_credentials`, deliberately. That function masks
    credentials that sit in a *recognisable position* - `user:pass@host`, or a
    `key=value` pair - and it is used on database connection strings where the
    path carries the database name and must survive.

    A webhook URL is different: the secret IS the path.

        _mask_credentials("https://hooks.slack.com/services/T0/B0/tok")
          -> unchanged

    so anything logging a webhook needs this instead. Measured, not assumed -
    three output plugins were relying on `_mask_credentials` for URLs it does
    not touch.
    """
    from urllib.parse import urlsplit

    try:
        parsed = urlsplit(url)
    except ValueError:
        return "<unparseable url>"
    if not parsed.scheme or not parsed.netloc:
        return "<redacted>"
    tail = "/..." if parsed.path.strip("/") or parsed.query else ""
    return f"{parsed.scheme}://{parsed.hostname or ''}{tail}"


def _mask_credentials(connection_string: str) -> str:
    """Mask passwords/keys in connection strings for safe logging.

    Errs towards over-masking: for a function whose whole job is keeping
    secrets out of logs, masking too much is a cosmetic problem while masking
    too little is a disclosure.
    """
    import re

    # URL-style credentials. The password is matched greedily up to the LAST
    # '@', because passwords may legitimately contain '@' - a non-greedy
    # [^@]+ stopped at the first one and left the remainder in the clear
    # ("mysql://admin:p@ssw0rd@host/db" -> "admin:****@ssw0rd@host/db").
    # `:/{1,3}` rather than `://`: a malformed connection string is still a
    # connection string, and `postgres:/user:pw@host/db` - a single slash,
    # typed by hand - sailed through unmasked into an error message. This
    # function's own docstring says it prefers over-masking, and a value
    # shaped like credentials is one whether or not the URI parses.
    masked = re.sub(r"(:/{1,3}[^:/@]+:).*(@)", r"\1****\2", connection_string)

    # key=value style, for every known credential key.
    for key in _CREDENTIAL_KEYS:
        masked = re.sub(
            rf"({re.escape(key)}\s*=\s*)[^;\s&]+",
            r"\1****",
            masked,
            flags=re.IGNORECASE,
        )
    return masked


def redact_url_in_message(message: str, url: str) -> str:
    """Strip a webhook URL out of an error message, whole or in pieces.

    `_redact_url` handles a URL on its own. This handles a message that
    embeds one, which is where the leaks were: urllib3 reports the host and
    the path separately and prints only the path --

        HTTPSConnectionPool(host='h', port=9): Max retries exceeded with
        url: /services/T0/B0/<token>

    -- so replacing the whole URL matched nothing. For a webhook the path is
    the entire credential, and these messages reach logs that are public for
    most open-source projects' CI.

    Three plugins each had their own inadequate guard: a whole-URL replace
    (webhook, teams), a `str(e).startswith("http")` test that never fired
    because the message starts with "HTTPSConnectionPool" (slack), and no
    redaction at all (teams' other path).
    """
    from urllib.parse import urlsplit

    # `"abc".replace("", x)` inserts x between every character, so an empty
    # url -- the case where the config never supplied one -- would shred the
    # message it is meant to protect. There is nothing to redact then anyway.
    if not url:
        return message

    redacted = message.replace(url, _redact_url(url))
    path = urlsplit(url).path
    if len(path) > 1:
        redacted = redacted.replace(path, "/...")
    return redacted
