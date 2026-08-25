# src/quivra/timeout/context.py
"""Timeout context implementation.

This module provides timeout context managers that can be used to enforce
time limits on operations. The implementation uses threading for cross-platform
compatibility (signal-based timeouts only work on Unix and in the main thread).
"""

import math
import threading
import time
from typing import Any

from ..errors import QuivraError
from ..errors import TimeoutExpiredError as CanonicalTimeoutExpiredError


class TimeoutExpiredError(CanonicalTimeoutExpiredError):
    """Raised when a timeout expires.

    Subclasses `quivra.errors.TimeoutExpiredError` deliberately. This class used
    to derive straight from `QuivraError`, so it was unrelated to the canonical
    one beyond a shared base - and `cli/main.py`'s exit-code table matches the
    canonical type. The `isinstance` test was always False, the mapping fell
    through to its CONFIG_ERROR default, and an expired timeout reported
    "Configuration Error" with exit 1 instead of ExitCode.TIMEOUT_ERROR (8).

    Two classes with one name, where the wrong one silently wins - findings 399
    and 400 in exception types rather than metric names.

    Kept as a subclass rather than replaced by the canonical class, because the
    two have genuinely different contracts: this one exposes `.seconds` and
    `.operation` as attributes and formats a clean message, while the canonical
    one carries them in `details` and appends them to the text. Six tests rely
    on the former. Inheriting fixes the dispatch without changing what callers
    see.

    Attributes:
        seconds: The timeout duration that was exceeded.
        operation: Optional description of the operation that timed out.
    """

    def __init__(
        self,
        seconds: float,
        operation: str = "",
        message: str = "",
    ) -> None:
        self.seconds = seconds
        self.operation = operation
        if message:
            super().__init__(message)
        elif operation:
            super().__init__(f"Operation '{operation}' timed out after {seconds:.1f}s")
        else:
            super().__init__(f"Operation timed out after {seconds:.1f}s")


class TimeoutContext:
    """A context manager that enforces a timeout on operations.

    Uses threading for cross-platform compatibility. Note that this
    timeout is cooperative - it works best with code that periodically
    checks for timeout or with I/O operations.

    For truly blocking operations (like CPU-bound computation), the
    timeout will only take effect when the Python interpreter gets
    a chance to run (e.g., at function boundaries or I/O operations).

    Example:
        timeout = TimeoutContext(seconds=5.0)

        with timeout:
            # This block will raise TimeoutExpiredError after 5 seconds
            while True:
                timeout.check()  # Cooperative check
                do_some_work()

    Thread Safety:
        The timeout context is thread-safe and can be used in multi-threaded
        applications. However, the timeout only applies to the block where
        the context manager is used.
    """

    def __init__(
        self,
        seconds: float,
        operation: str = "",
    ) -> None:
        """Initialize a timeout context.

        Args:
            seconds: Maximum duration in seconds. Must be positive.
            operation: Optional description for error messages.

        Raises:
            ValueError: If seconds is not positive.
        """
        if seconds <= 0:
            raise ValueError(f"Timeout must be a finite positive number, got {seconds}")
        if not math.isfinite(seconds):
            # NaN and the infinities all pass `seconds > 0` or fail it in ways
            # that produce a nonsense deadline: `monotonic() + inf` never
            # expires, and `+ nan` compares False against everything, so
            # `is_expired` stays False forever - a timeout that silently does
            # not time out.
            raise ValueError(f"Timeout must be a finite positive number, got {seconds}")

        self.seconds = seconds
        self.operation = operation
        self._deadline: float | None = None
        self._expired = False
        self._lock = threading.Lock()

    def __enter__(self) -> "TimeoutContext":
        """Start the timeout countdown."""
        with self._lock:
            self._deadline = time.monotonic() + self.seconds
            self._expired = False
        return self

    def __exit__(
        self,
        exc_type: type | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> None:
        """Clean up the timeout context."""
        with self._lock:
            self._deadline = None

    @property
    def is_expired(self) -> bool:
        """Check if the timeout has expired.

        Returns:
            True if the deadline has passed, False otherwise.
        """
        with self._lock:
            if self._expired:
                return True
            if self._deadline is None:
                return False
            if time.monotonic() >= self._deadline:
                self._expired = True
                return True
            return False

    @property
    def remaining(self) -> float:
        """Get the remaining time before timeout.

        Returns:
            Remaining seconds, or 0.0 if expired/no deadline set.
        """
        with self._lock:
            if self._deadline is None:
                return 0.0
            remaining = self._deadline - time.monotonic()
            return max(0.0, remaining)

    def check(self) -> None:
        """Check if timeout has expired and raise if so.

        This method should be called periodically in long-running
        operations to enable cooperative timeout checking.

        Raises:
            TimeoutExpiredError: If the timeout has expired.
        """
        if self.is_expired:
            raise TimeoutExpiredError(
                seconds=self.seconds,
                operation=self.operation,
            )

    def __repr__(self) -> str:
        state = "expired" if self.is_expired else f"{self.remaining:.1f}s remaining"
        return f"TimeoutContext({self.seconds}s, {state})"


class NullTimeoutContext:
    """A no-op timeout context for when timeout enforcement is disabled.

    This can be used as a default when no timeout is configured,
    avoiding the need for None checks throughout the code.

    Example:
        def process(timeout: TimeoutContext = NullTimeoutContext()):
            with timeout:
                for item in items:
                    timeout.check()  # No-op for NullTimeoutContext
                    process_item(item)
    """

    def __enter__(self) -> "NullTimeoutContext":
        """No-op enter."""
        return self

    def __exit__(
        self,
        exc_type: type | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> None:
        """No-op exit."""
        pass

    @property
    def is_expired(self) -> bool:
        """Never expired."""
        return False

    @property
    def remaining(self) -> float:
        """Infinite remaining time (represented as a very large number)."""
        return float("inf")

    def check(self) -> None:
        """No-op check - never raises."""
        pass

    def __repr__(self) -> str:
        return "NullTimeoutContext()"
