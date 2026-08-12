"""Shared helpers for the interactive `questionary`-based builder prompts."""

from typing import Any

from ...log import logger


def safe_print(print_result: Any) -> None:
    """Flushes a `questionary.print(...)` result to the terminal.

    `.ask()` on a print result is display-only and has no meaningful return
    value; it's still wrapped defensively since it can raise on non-TTY
    output streams (e.g. piped/redirected stdout), which shouldn't abort the
    whole interactive builder session.
    """
    if print_result is None:
        return
    try:
        print_result.ask()
    except Exception:
        logger.debug("Failed to flush builder prompt output", exc_info=True)
