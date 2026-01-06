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
        verbosity: Increase verbosity level (default: 0 = INFO).
                   1 = DEBUG.
        quiet: Surpress non-error logs (default: False).
               If True, sets level to ERROR.
        level_name: Explicit log level name (e.g. "DEBUG", "WARNING").
                    Overrides verbosity/quiet if provided.
        redact_secrets: Whether to apply sensitive data redaction filter.
    """
    level = logging.INFO

    if level_name:
        found_level = getattr(logging, level_name.upper(), None)
        if isinstance(found_level, int):
            level = found_level
    elif quiet:
        level = logging.ERROR
    elif verbosity >= 1:
        level = logging.DEBUG

    # Create handler
    rich_handler = RichHandler(rich_tracebacks=True, markup=True)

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

    # Silence noisy libraries if needed (optional)
    if level > logging.DEBUG:
        logging.getLogger("polars").setLevel(logging.WARNING)

    # If verbosity is high, we might want to see third party debug logs,
    # otherwise we might keep them at INFO/WARNING.
    if verbosity < 1:
        # Suppress other chatty libraries here if needed
        pass
