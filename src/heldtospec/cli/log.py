from __future__ import annotations

import logging
from pathlib import Path

from rich.logging import RichHandler

from ..log import (
    DEFAULT_LOG_LEVEL,
    ENV_FILE_NAME,
    LOGGER_NAME,
    get_log_level_from_env,
)
from ..observability.json_formatter import HeldToSpecJsonFormatter
from ..observability.types import LogFormat
from ..redaction import RedactingFilter


def _env_level() -> int:
    """The log level named by the environment, or the default if it names none.

    An unparseable name falls back rather than raising: `heldtospec.log` already
    warns about it at import, and a bad `LOG_LEVEL` in some ambient .env should
    not stop the CLI from running.
    """
    resolved = getattr(logging, get_log_level_from_env(Path(ENV_FILE_NAME)), None)
    if isinstance(resolved, int):
        return resolved
    return int(getattr(logging, DEFAULT_LOG_LEVEL))


def configure_logging(
    verbosity: int = 0,
    quiet: bool = False,
    level_name: str | None = None,
    redact_secrets: bool = False,
    log_format: str = "text",
) -> None:
    """Configures the logging.

    Args:
        verbosity: Verbosity level (default: 0 = WARNING for third-party libs).
        quiet: Surpress non-error logs.
        level_name: Explicit log level name.
        redact_secrets: Whether to apply sensitive data redaction filter.
        log_format: A `LogFormat` value - "text" (rich console) or "json"
            (structured).
    """
    # Determine heldtospec log level.
    #
    # The environment is the floor, not `logging.INFO`. `HELDTOSPEC_LOG_LEVEL` and
    # `LOG_LEVEL` are documented in docs/ENV_REFERENCE.md and read at import in
    # `heldtospec.log`, which made them work for library callers and silently do
    # nothing under the CLI: this function then overwrote the level with a
    # hardcoded INFO. `HELDTOSPEC_LOG_LEVEL=ERROR heldtospec -c config.yaml` printed
    # every INFO line regardless.
    #
    # `get_log_level_from_env` is called here rather than reusing the value
    # `heldtospec.log` computed at import so that the environment is read when the
    # CLI runs, not whenever the module first happened to be imported.
    level = _env_level()

    if level_name:
        found_level = getattr(logging, level_name.upper(), None)
        if isinstance(found_level, int):
            level = found_level
    elif quiet:
        level = logging.ERROR
    elif verbosity >= 1:
        level = logging.DEBUG

    # Create handler
    handler: logging.Handler

    # `LogFormat.JSON.value`, not a bare "json": the enum exists to name
    # these two strings once, and a free-string comparison here would fail
    # silently on a typo rather than at the argument parser.
    if log_format == LogFormat.JSON.value:
        handler = logging.StreamHandler()
        handler.setFormatter(HeldToSpecJsonFormatter())
        # Apply standard level to handler
        handler.setLevel(level)
    else:
        # Create handler with enhanced options for high verbosity
        show_path = verbosity >= 3
        rich_handler = RichHandler(
            rich_tracebacks=True,
            # markup=False deliberately. Log messages carry column names,
            # file paths and error text, none of which is markup. With
            # markup=True a column called `a[/b]c` made Rich raise
            # MarkupError inside the handler; logging swallows handler
            # exceptions, so the message was lost and a traceback was dumped
            # to stderr in its place. A real run over such a CSV produced two
            # of them. Nothing in heldtospec's own logging embeds markup - grep
            # for `[/bold]`-style tags in logger calls returns nothing - so
            # this only ever cost us.
            markup=False,
            show_path=show_path,
            tracebacks_show_locals=verbosity >= 3,
        )
        handler = rich_handler

    if redact_secrets:
        handler.addFilter(RedactingFilter())

    # Configure the root logger
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[handler],
        force=True,  # Override any existing config
    )

    # Ensure heldtospec logger follows this level
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)

    # ...and that redaction actually covers heldtospec's own messages.
    #
    # The filter above is attached to the handler `basicConfig` installs on the
    # ROOT logger. The heldtospec logger has its own handler and `propagate=False`,
    # so its records never reach the root handler - and therefore never met the
    # filter. `--redact-secrets` silently did nothing for the logs most likely
    # to contain credentials; verified in a subprocess against real stderr:
    #
    #   ERROR [heldtospec] connecting with password=hunter2 token=abc123
    #
    # Filters are attached per handler, and adding the same filter twice would
    # redact twice (harmless but wasteful), so each handler is checked first.
    if redact_secrets:
        for existing in logger.handlers:
            if not any(isinstance(f, RedactingFilter) for f in existing.filters):
                existing.addFilter(RedactingFilter())

    # Third-party library verbosity based on -v count
    if verbosity >= 2:
        # -vv: Allow DEBUG from third-party libs
        pass  # Root level already set to DEBUG
    elif verbosity >= 1:
        # -v: DEBUG for heldtospec, but INFO for third-party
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
