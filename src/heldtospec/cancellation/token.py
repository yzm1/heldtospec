# src/heldtospec/cancellation/token.py
"""CancellationToken implementation for cooperative cancellation.

This module provides a thread-safe cancellation token that allows
long-running operations to be gracefully cancelled.
"""

import contextlib
import threading
from typing import Callable

# Re-exported, not redefined. This module used to declare its own
# `OperationCancelledError(Exception)` alongside the one in `errors.py`, so
# there were two unrelated classes with the same name. `raise_if_cancelled()`
# raised this module's, while `heldtospec.OperationCancelledError` - the one in
# `__all__`, the one users are told to catch - was the other. The documented
# `except OperationCancelledError` therefore did not catch a cancellation, and
# neither did `except HeldToSpecError`, since this one was not in that hierarchy
# at all. It also slipped past `retry._NEVER_RETRY` and
# `registry._CONTROL_FLOW_ERRORS`, both of which name the `errors.py` class,
# so a cancelled operation was retried with backoff.
#
# An alias, not a subclass: a subclass would leave `except` clauses written
# against either name silently missing the other, which is the same trap.
from ..errors import OperationCancelledError

__all__ = ["CancellationToken", "OperationCancelledError"]


class CancellationToken:
    """A token that can be used to signal cancellation to running operations.

    This is a cooperative cancellation mechanism - the code performing work
    must periodically check the token's `is_cancelled` property and respond
    appropriately (typically by raising OperationCancelledError).

    Thread-safe: The token can be cancelled from any thread and checked
    from any other thread.

    Example:
        token = CancellationToken()

        # In worker code:
        def long_running_task(cancel_token: CancellationToken | None = None):
            for i in range(1000):
                if cancel_token is not None:
                    cancel_token.raise_if_cancelled()
                do_work(i)

        # In controlling code (e.g., signal handler):
        signal.signal(signal.SIGINT, lambda *_: token.cancel())
        try:
            long_running_task(token)
        except OperationCancelledError:
            print("Cancelled!")
    """

    def __init__(self) -> None:
        """Initialize a new cancellation token in the non-cancelled state."""
        self._cancelled = False
        self._lock = threading.Lock()
        self._callbacks: list[Callable[[], None]] = []

    @property
    def is_cancelled(self) -> bool:
        """Check if cancellation has been requested.

        Returns:
            True if cancel() has been called, False otherwise.
        """
        with self._lock:
            return self._cancelled

    def cancel(self) -> None:
        """Request cancellation.

        This sets the is_cancelled flag to True and invokes any registered
        callbacks. Calling cancel() multiple times has no additional effect.

        This method is thread-safe and can be called from signal handlers.
        """
        with self._lock:
            if self._cancelled:
                return  # Already cancelled
            self._cancelled = True
            callbacks = self._callbacks.copy()

        # Invoke callbacks outside the lock to prevent deadlocks
        for callback in callbacks:
            with contextlib.suppress(Exception):
                callback()

    def on_cancel(self, callback: Callable[[], None]) -> None:
        """Register a callback to be invoked when cancellation is requested.

        If the token is already cancelled, the callback is invoked immediately.

        Args:
            callback: A callable that takes no arguments. Will be called when
                     cancel() is invoked.
        """
        with self._lock:
            already_cancelled = self._cancelled
            if not already_cancelled:
                self._callbacks.append(callback)

        # Outside the lock, for the same reason cancel() does it: `_lock` is a
        # plain Lock, not an RLock, so a callback that touches the token at all
        # - even reading `is_cancelled` - deadlocked the calling thread.
        if already_cancelled:
            with contextlib.suppress(Exception):
                callback()

    def reset(self) -> None:
        """Reset the token to the non-cancelled state.

        This clears the cancelled flag and all registered callbacks.
        Use with caution - generally tokens should not be reused.
        """
        with self._lock:
            self._cancelled = False
            self._callbacks.clear()

    def raise_if_cancelled(self, message: str = "Operation was cancelled") -> None:
        """Raise OperationCancelledError if cancellation has been requested.

        This is a convenience method for checking cancellation in a loop.

        Args:
            message: Custom message for the exception.

        Raises:
            OperationCancelledError: If is_cancelled is True.
        """
        if self.is_cancelled:
            raise OperationCancelledError(message)

    # Deliberately no __bool__.
    #
    # It used to return `not self.is_cancelled`, so `while token:` read as
    # "while not cancelled". That inverted every cancellation check in the
    # codebase, because the ordinary Python idiom for an optional argument is
    # `if token:` meaning "was one supplied?". All five call sites were:
    #
    #     if cancellation_token:
    #         cancellation_token.raise_if_cancelled()
    #
    # which entered the block only while the token was *not* cancelled - so
    # `raise_if_cancelled()` was reachable exactly when it had nothing to do,
    # and skipped the moment cancellation happened. A pipeline handed an
    # already-cancelled token ran every task to completion.
    #
    # The class's own docstring had the same bug
    # (`if cancel_token and cancel_token.is_cancelled`), which short-circuits
    # on a cancelled token. When a type's truthiness fools its own
    # documentation, the truthiness is the defect. Without __bool__ a token is
    # always truthy, `if token:` means what it appears to mean, and callers
    # ask `token.is_cancelled` when they mean that.

    def __repr__(self) -> str:
        status = "cancelled" if self.is_cancelled else "active"
        return f"CancellationToken({status})"
