from __future__ import annotations

import logging
from typing import Optional

from rich.logging import RichHandler

from ..log import LOGGER_NAME
from ..redaction import RedactingFilter


def configure_logging(
    verbosity: int = 0,
    quiet: bool = False,
    level_name: str | None = None,
    redact_secrets: bool = False,
) -> None:
    """Configures the logging using RichHandler.

    Args:
        verbosity: Verbosity level (default: 0 = WARNING for third-party libs).
                   0 = INFO for quivra, WARNING for libs
                   1 (-v) = DEBUG for quivra, INFO for libs
                   2 (-vv) = DEBUG for quivra, DEBUG for libs
                   3+ (-vvv) = DEBUG for all with full traceback context
        quiet: Surpress non-error logs (default: False).
               If True, sets level to ERROR.
        level_name: Explicit log level name (e.g. "DEBUG", "WARNING").
                    Overrides verbosity/quiet if provided.
        redact_secrets: Whether to apply sensitive data redaction filter.
    """
    # Determine quivra log level
    level = logging.INFO

    if level_name:
        found_level = getattr(logging, level_name.upper(), None)
        if isinstance(found_level, int):
            level = found_level
    elif quiet:
        level = logging.ERROR
    elif verbosity >= 1:
        level = logging.DEBUG

    # Create handler with enhanced options for high verbosity
    show_path = verbosity >= 3
    rich_handler = RichHandler(
        rich_tracebacks=True,
        markup=True,
        show_path=show_path,
        tracebacks_show_locals=verbosity >= 3,
    )

    if redact_secrets:
        rich_handler.addFilter(RedactingFilter())

    # Configure the root logger
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[rich_handler],
        force=True,  # Override any existing config
    )

    # Ensure quivra logger follows this level
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)

    # Third-party library verbosity based on -v count
    if verbosity >= 2:
        # -vv: Allow DEBUG from third-party libs
        pass  # Root level already set to DEBUG
    elif verbosity >= 1:
        # -v: DEBUG for quivra, but INFO for third-party
        logging.getLogger("polars").setLevel(logging.INFO)
        logging.getLogger("httpx").setLevel(logging.INFO)
        logging.getLogger("urllib3").setLevel(logging.INFO)
        logging.getLogger("fsspec").setLevel(logging.INFO)
    else:
        # Default: Suppress third-party noise
        logging.getLogger("polars").setLevel(logging.WARNING)
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("urllib3").setLevel(logging.WARNING)
        logging.getLogger("fsspec").setLevel(logging.WARNING)
