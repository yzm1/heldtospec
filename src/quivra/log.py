# --- src/quivra/log.py ---
"""
Quivra logging configuration and utilities.

This module sets up the centralized logging system for Quivra.
All modules should use `logging.getLogger(__name__)` to create
module-specific loggers that inherit from the root 'quivra' logger.

Example:
    >>> import logging
    >>> logger = logging.getLogger(__name__)
    >>> logger.info("Operation completed")
"""

import logging
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

# --- Configuration ---
DEFAULT_LOG_LEVEL = "INFO"
ENV_FILE_NAME = ".env"
LOGGER_NAME = "quivra"


# --- Helper Function ---
def get_log_level_from_env(env_path: Path) -> str:
    """Reads log level from .env file, returning default if not found/invalid."""
    level_str = DEFAULT_LOG_LEVEL
    if env_path.exists() and env_path.is_file():
        try:
            content = env_path.read_text(encoding="utf-8").strip()
            if "=" in content:
                key, value = content.split("=", 1)
                if key.strip().upper() == "LOG_LEVEL":
                    level_str = value.strip().upper()
            elif content:
                level_str = content.upper()
        except Exception as e:
            print(
                f"[PRE-LOG WARNING] Failed to parse .env file at {env_path}: {e}",
                file=sys.stderr,
            )
            level_str = DEFAULT_LOG_LEVEL
    return level_str


# --- Initialization ---
_log_level_str = get_log_level_from_env(Path(ENV_FILE_NAME))
_numeric_level = getattr(logging, _log_level_str, None)

if not isinstance(_numeric_level, int):
    print(
        f"[PRE-LOG WARNING] Invalid log level '{_log_level_str}' found, defaulting to {DEFAULT_LOG_LEVEL}.",
        file=sys.stderr,
    )
    _numeric_level = getattr(logging, DEFAULT_LOG_LEVEL)
    _log_level_str = DEFAULT_LOG_LEVEL

# Get the specific logger for the application *before* basicConfig
# This allows tests to potentially capture logs even if basicConfig runs multiple times
logger = logging.getLogger(LOGGER_NAME)

# Configure root logger only if our specific logger has no handlers yet
# This tries to prevent interference from multiple basicConfig calls in tests
if not logger.hasHandlers():
    logging.basicConfig(
        level=_numeric_level,
        format="%(levelname)-8s [%(name)s] %(message)s",
        handlers=[logging.StreamHandler(sys.stderr)],
        # force=True # Avoid force=True as it can interfere with pytest caplog
    )
    # Ensure our specific logger gets the level set by basicConfig
    logger.setLevel(_numeric_level)
    # Ensure it has a handler if basicConfig didn't add one (defensive)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        formatter = logging.Formatter("%(levelname)-8s [%(name)s] %(message)s")
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.propagate = False  # Prevent double logging if root also got configured
else:
    # If handlers already exist (e.g., from pytest), just set the level
    logger.setLevel(_numeric_level)
    for handler in logger.handlers:  # type: ignore[assignment]
        handler.setLevel(_numeric_level)


# Initial log message
logger.debug(
    f"Quivra logger '{LOGGER_NAME}' initialized. Effective log level: {_log_level_str} (numeric: {_numeric_level})"
)


# Function to allow changing level dynamically (e.g., from CLI args)
def set_log_level(level_name: str) -> None:
    """Sets the logging level for the Quivra logger."""
    new_level_val = getattr(logging, level_name.upper(), None)
    if isinstance(new_level_val, int):
        logger.setLevel(new_level_val)
        # Also update handlers associated *only* with this logger
        for handler in logger.handlers:
            handler.setLevel(new_level_val)
        # Use logger.info which respects the new level
        logger.info(f"Log level for '{LOGGER_NAME}' set to {level_name.upper()}")
    else:
        logger.warning(f"Attempted to set invalid log level: {level_name}")


def get_logger(name: str | None = None) -> logging.Logger:
    """Get a Quivra logger for the given module.

    Creates or retrieves a logger in the 'quivra.*' hierarchy. All loggers
    automatically inherit configuration from the root 'quivra' logger.

    Args:
        name: Module name (typically __name__). If None, returns root quivra logger.

    Returns:
        Configured logger instance.

    Example:
        >>> from quivra.log import get_logger
        >>> logger = get_logger(__name__)
        >>> logger.info("Processing started")

    Note:
        Prefer using `logging.getLogger(__name__)` directly in modules.
        This function is provided for convenience and backwards compatibility.
    """
    if name is None:
        return logging.getLogger(LOGGER_NAME)

    # Ensure name starts with "quivra."
    if not name.startswith("quivra."):
        if name == "quivra":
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
        >>> with log_execution(logger, "data ingestion"):
        >>>     load_data()
        INFO: Starting data ingestion
        INFO: Completed data ingestion in 2.34s

        >>> with log_execution(logger, "validation", level=logging.DEBUG):
        >>>     validate_data()
        DEBUG: Starting validation
        DEBUG: Completed validation in 0.15s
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
        >>> log_data_info(logger, "Loaded", source="orders.csv", rows=1000, columns=5)
        INFO: Loaded data from orders.csv (1000 rows, 5 columns)

        >>> log_data_info(logger, "Processed", rows=1000)
        INFO: Processed data (1000 rows)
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
