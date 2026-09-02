"""Run-scoped context shared by logging and its formatters.

The correlation id lives here rather than in `heldtospec.log` so that
`json_formatter` can read it without importing `log`, which imports the
formatter. One contextvar, one owner, no cycle.
"""

import contextvars
import uuid
from collections.abc import Generator
from contextlib import contextmanager

#: Identifies one logical run across every log line it produces. Unset by
#: default, and absent from the log record when unset rather than present as
#: null -- a line claiming a correlation it does not have is worse than one
#: that says nothing.
correlation_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "correlation_id", default=None
)


@contextmanager
def correlation_scope(id_val: str | None = None) -> Generator[None, None, None]:
    """Set a correlation id for the duration of the context.

    Generates a UUID when none is given. The token is reset on exit, so nested
    scopes restore the outer value rather than clearing it.
    """
    token = correlation_id.set(id_val if id_val is not None else str(uuid.uuid4()))
    try:
        yield
    finally:
        correlation_id.reset(token)
