import logging
import sys
from typing import TextIO

from quivra.observability.json_formatter import QuivraJsonFormatter
from quivra.observability.types import LogFormat


def setup_logging(
    level: str | int = logging.INFO,
    fmt: LogFormat = LogFormat.TEXT,
    stream: TextIO = sys.stderr,
) -> None:
    """
    Configures the root 'quivra' logger.

    Args:
        level: Logging level (e.g. "INFO", logging.DEBUG)
        fmt: LogFormat enum (TEXT or JSON)
        stream: Output stream (default stderr)
    """
    logger = logging.getLogger("quivra")

    # Remove existing handlers to avoid duplicates during re-configuration
    for h in logger.handlers[:]:
        logger.removeHandler(h)

    logger.setLevel(level)
    logger.propagate = False  # Isolate from root python logger

    handler = logging.StreamHandler(stream)

    if fmt == LogFormat.JSON:
        handler.setFormatter(QuivraJsonFormatter())
    else:
        # Standard text format
        handler.setFormatter(
            logging.Formatter("%(levelname)-8s [%(name)s] %(message)s")
        )

    logger.addHandler(handler)

    # Log an initial message indicating configuration (useful for debugging init issues)
    # logger.debug(f"Logging configured: level={level}, format={fmt}")
