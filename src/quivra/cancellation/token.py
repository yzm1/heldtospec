# src/quivra/cancellation/token.py
"""CancellationToken implementation for cooperative cancellation.

This module provides a thread-safe cancellation token that allows
long-running operations to be gracefully cancelled.
"""

import threading
from typing import Callable, List


class OperationCancelledError(Exception):
    """Raised when an operation is cancelled via CancellationToken."""

    def __init__(self, message: str = "Operation was cancelled"):
        super().__init__(message)
        self.message = message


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
                if cancel_token and cancel_token.is_cancelled:
                    raise OperationCancelledError("Task was cancelled")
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
            try:
                callback()
            except Exception:
                # Don't let callback errors prevent cancellation
                pass

    def on_cancel(self, callback: Callable[[], None]) -> None:
        """Register a callback to be invoked when cancellation is requested.

        If the token is already cancelled, the callback is invoked immediately.

        Args:
            callback: A callable that takes no arguments. Will be called when
                     cancel() is invoked.
        """
        with self._lock:
            if self._cancelled:
                # Already cancelled - invoke immediately
                callback()
            else:
                self._callbacks.append(callback)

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

    def __bool__(self) -> bool:
        """Allow using the token in boolean context.

        Returns:
            True if NOT cancelled (i.e., safe to continue).

        Example:
            while token:  # Continues while not cancelled
                do_work()
        """
        return not self.is_cancelled

    def __repr__(self) -> str:
        status = "cancelled" if self.is_cancelled else "active"
        return f"CancellationToken({status})"
