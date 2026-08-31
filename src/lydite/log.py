# --- src/lydite/log.py ---
"""
Lydite logging configuration and utilities.

This module sets up the centralized logging system for Lydite.
All modules should use `logging.getLogger(__name__)` to create
module-specific loggers that inherit from the root 'lydite' logger.

Example:
    >>> import logging
    >>> logger = logging.getLogger(__name__)
    >>> logger.info("Operation completed")
"""

import contextvars
import datetime
import json
import logging
import os
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator

# --- Configuration ---
DEFAULT_LOG_LEVEL = "INFO"
ENV_FILE_NAME = ".env"
LOGGER_NAME = "lydite"

# --- Context ---
correlation_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "correlation_id", default=None
)


# --- Formatters ---
class JSONFormatter(logging.Formatter):
    """
    Formatter that outputs JSON strings with structured data.
    """

    def format(self, record: logging.LogRecord) -> str:
        data: dict[str, Any] = {
            "timestamp": datetime.datetime.fromtimestamp(record.created).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        # Add correlation ID if present
        cid = correlation_id.get()
        if cid:
            data["correlation_id"] = cid

        # Add exception info if present
        if record.exc_info:
            data["exception"] = self.formatException(record.exc_info)

        # Merge extra fields
        if hasattr(record, "extra_data"):
            data.update(record.extra_data)  # type: ignore

        return json.dumps(data)


# --- Helper Function ---
#: Environment variables consulted for the log level, in precedence order.
#: LYDITE_LOG_LEVEL is the documented, namespaced form (docs/DEBUGGING.md,
#: docs/FEATURES.md); LOG_LEVEL is the generic form used by docs/DEPLOYMENT.md's
#: docker-compose example. Both were previously ignored entirely.
_LOG_LEVEL_ENV_VARS = ("LYDITE_LOG_LEVEL", "LOG_LEVEL")


def get_log_level_from_env(env_path: Path) -> str:
    """Resolve the log level from the environment, falling back to a .env file.

    Precedence: LYDITE_LOG_LEVEL > LOG_LEVEL > LOG_LEVEL in `env_path` > default.

    The .env file is parsed line by line. An earlier version split the *entire*
    file on the first "=", which meant the level was unusable on any multi-line
    .env and - far worse - the whole file (a conventional home for secrets) was
    echoed to stderr in the "invalid level" warning. File contents are never
    included in output here; only the key and path are.
    """
    for var in _LOG_LEVEL_ENV_VARS:
        value = os.environ.get(var)
        if value and value.strip():
            return value.strip().upper()

    if env_path.exists() and env_path.is_file():
        try:
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                if key.strip().upper() == "LOG_LEVEL":
                    return value.strip().strip("\"'").upper()
        except OSError as e:
            # Report the failure without echoing any file content.
            print(
                f"[PRE-LOG WARNING] Could not read {env_path}: {e.__class__.__name__}",
                file=sys.stderr,
            )
    return DEFAULT_LOG_LEVEL


# --- Initialization ---
_log_level_str = get_log_level_from_env(Path(ENV_FILE_NAME))
_numeric_level = getattr(logging, _log_level_str, None)

if not isinstance(_numeric_level, int):
    # Truncate before echoing: this value comes from the environment or a .env
    # file, and must never become a channel for dumping secrets to stderr.
    _shown = _log_level_str[:20] + ("..." if len(_log_level_str) > 20 else "")
    print(
        f"[PRE-LOG WARNING] Invalid log level '{_shown}' found, defaulting to {DEFAULT_LOG_LEVEL}.",
        file=sys.stderr,
    )
    _numeric_level = getattr(logging, DEFAULT_LOG_LEVEL)
    _log_level_str = DEFAULT_LOG_LEVEL

# Check for log format preference
_log_format_str = os.environ.get("LYDITE_LOG_FORMAT", "text").lower()
_use_json = _log_format_str == "json"

# Get the specific logger for the application *before* basicConfig
# This allows tests to potentially capture logs even if basicConfig runs multiple times
logger = logging.getLogger(LOGGER_NAME)

# Configure root logger only if our specific logger has no handlers yet
# This tries to prevent interference from multiple basicConfig calls in tests
if not logger.hasHandlers():
    handler = logging.StreamHandler(sys.stderr)

    formatter: logging.Formatter
    if _use_json:
        formatter = JSONFormatter()
    else:
        formatter = logging.Formatter("%(levelname)-8s [%(name)s] %(message)s")

    handler.setFormatter(formatter)

    # Attach the handler to the lydite logger itself, NOT to root via
    # basicConfig. basicConfig installs handlers on the ROOT logger, and
    # propagate=False immediately below cuts this logger off from root - so
    # the handler built above was unreachable and every lydite log record was
    # discarded. Anyone using lydite as a library (rather than through the
    # CLI, which calls configure_logging() and installs its own handler) saw
    # complete silence, including warnings and errors.
    logger.addHandler(handler)
    logger.setLevel(_numeric_level)
    logger.propagate = False  # Prevent double logging via the root logger
else:
    # If handlers already exist (e.g., from pytest), just set the level
    logger.setLevel(_numeric_level)
    for handler in logger.handlers:  # type: ignore[assignment]
        handler.setLevel(_numeric_level)


# Initial log message
if _use_json and not logger.hasHandlers():
    # logger already logged? No, logger.debug is below.
    pass

logger.debug(
    f"Lydite logger '{LOGGER_NAME}' initialized. Effective log level: {_log_level_str} (numeric: {_numeric_level}). Format: {'JSON' if _use_json else 'Text'}"
)


# Function to allow changing level dynamically (e.g., from CLI args)
def set_log_level(level_name: str) -> None:
    """Sets the logging level for the Lydite logger."""
    new_level_val = getattr(logging, level_name.upper(), None)
    if isinstance(new_level_val, int):
        logger.setLevel(new_level_val)
        for handler in logger.handlers:
            handler.setLevel(new_level_val)


@contextmanager
def correlation_scope(id_val: str | None = None) -> Generator[None, None, None]:
    """
    Context manager to set a correlation ID for the duration of the context.
    If no ID is provided, a new UUID is generated.
    """
    if id_val is None:
        id_val = str(uuid.uuid4())

    token = correlation_id.set(id_val)
    try:
        yield
    finally:
        correlation_id.reset(token)


def configure_logging(level: str | None = None, json_format: bool = False) -> None:
    """
    Reconfigures the Lydite logger with a new level and/or format.
    Useful for CLI tools to override defaults.
    """
    if level:
        set_log_level(level)

    # Re-apply handlers logic
    # We want to replace the main StreamHandler but keep others (if any, though rare)
    # Actually, usually for CLI we just want to reset the main console output.

    # 1. Identify existing StreamHandler to stderr
    target_handler = None
    for h in logger.handlers:
        if isinstance(h, logging.StreamHandler) and h.stream == sys.stderr:
            target_handler = h
            break

    if target_handler:
        logger.removeHandler(target_handler)

    # 2. Add new handler
    handler = logging.StreamHandler(sys.stderr)
    formatter: logging.Formatter
    if json_format:
        formatter = JSONFormatter()
    else:
        formatter = logging.Formatter("%(levelname)-8s [%(name)s] %(message)s")

    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.propagate = False


def get_logger(name: str | None = None) -> logging.Logger:
    """Get a Lydite logger for the given module.

    Creates or retrieves a logger in the 'lydite.*' hierarchy. All loggers
    automatically inherit configuration from the root 'lydite' logger.

    Args:
        name: Module name (typically __name__). If None, returns root lydite logger.

    Returns:
        Configured logger instance.

    Example:
        >>> from lydite.log import get_logger
        >>> logger = get_logger(__name__)
        >>> logger.info("Processing started")

    Note:
        Prefer using `logging.getLogger(__name__)` directly in modules.
        This function is provided for convenience and backwards compatibility.
    """
    if name is None:
        return logging.getLogger(LOGGER_NAME)

    # Ensure name starts with "lydite."
    if not name.startswith("lydite."):
        if name == "lydite":
            return logging.getLogger(LOGGER_NAME)
        # Handle cases where name might be absolute module path
        name = f"{LOGGER_NAME}.{name}"

    return logging.getLogger(name)


@contextmanager
def log_execution(
    logger: logging.Logger, operation: str, level: int = logging.INFO
) -> Generator[None, None, None]:
    """Context manager for logging operation start/end with timing.

    Logs the start of an operation, executes the block, and logs completion
    with elapsed time. Useful for tracking performance of key operations.

    Args:
        logger: Logger instance to use for messages.
        operation: Description of the operation being performed.
        level: Logging level to use (default: INFO).

    Example:
        Written as a plain block rather than a doctest: the lines below are
        emitted to the logger, not to stdout, so a doctest would assert output
        that never arrives. (The original used `>>>` for the continuation
        lines too, which is not valid doctest syntax.)

        .. code-block:: python

            with log_execution(logger, "data ingestion"):
                load_data()
            # logs: INFO Starting data ingestion
            #       INFO Completed data ingestion in 2.34s

            with log_execution(logger, "validation", level=logging.DEBUG):
                validate_data()
            # logs: DEBUG Starting validation
            #       DEBUG Completed validation in 0.15s
    """
    logger.log(level, f"Starting {operation}")
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed = time.perf_counter() - start
        logger.log(level, f"Completed {operation} in {elapsed:.2f}s")


def log_data_info(
    logger: logging.Logger,
    operation: str,
    source: str | None = None,
    rows: int | None = None,
    columns: int | None = None,
) -> None:
    """Log information about data being processed.

    Provides a standardized format for logging data operations with
    consistent information about source, size, and shape.

    Args:
        logger: Logger instance to use.
        operation: Operation being performed (e.g., "Loaded", "Processed").
        source: Data source name or path.
        rows: Number of rows in the dataset.
        columns: Number of columns in the dataset.

    Example:
        The messages below go to the logger, not to stdout, so this is a plain
        block rather than a doctest.

        .. code-block:: python

            log_data_info(logger, "Loaded", source="orders.csv", rows=1000, columns=5)
            # logs: INFO Loaded data from orders.csv (1000 rows, 5 columns)

            log_data_info(logger, "Processed", rows=1000)
            # logs: INFO Processed data (1000 rows)
    """
    parts = [operation]
    if source:
        parts.append(f"from {source}")

    size_parts = []
    if rows is not None:
        size_parts.append(f"{rows} rows")
    if columns is not None:
        size_parts.append(f"{columns} columns")

    if size_parts:
        parts.append(f"({', '.join(size_parts)})")

    logger.info(" ".join(parts))
