# src/quivra/cli/signals.py
"""Signal handling for CLI commands.

This module provides a SignalHandler that translates Unix signals (SIGINT, SIGTERM)
into CancellationToken cancellation. This allows CLI commands to gracefully
handle interrupts like Ctrl+C.

Example usage:
    from quivra.cancellation import CancellationToken
    from quivra.cli.signals import SignalHandler

    token = CancellationToken()
    with SignalHandler(token):
        # Run long operation that checks token.is_cancelled
        run_analysis(df, cancellation_token=token)
"""

import signal
import sys
from types import FrameType
from typing import Any, Callable, Optional

from ..cancellation import CancellationToken
from ..log import logger


class SignalHandler:
    """Context manager that handles Unix signals for graceful shutdown.

    When used as a context manager, it installs signal handlers for SIGINT
    (Ctrl+C) and SIGTERM that trigger cancellation on the provided token.

    The original signal handlers are restored when exiting the context.

    Attributes:
        token: The CancellationToken to cancel on signal receipt.
        signals_received: Count of signals received (for double-press detection).

    Example:
        token = CancellationToken()
        with SignalHandler(token) as handler:
            while not token.is_cancelled:
                do_work()
                token.check()  # Will raise OperationCancelledError if cancelled
    """

    def __init__(
        self,
        token: CancellationToken,
        *,
        force_exit_on_second_signal: bool = True,
        message_on_first_signal: str = "Received interrupt, cancelling... (press Ctrl+C again to force quit)",
    ) -> None:
        """Initialize the signal handler.

        Args:
            token: The CancellationToken to cancel when signals are received.
            force_exit_on_second_signal: If True, a second signal will force exit.
            message_on_first_signal: Message to display on first signal receipt.
        """
        self.token = token
        self.force_exit_on_second_signal = force_exit_on_second_signal
        self.message_on_first_signal = message_on_first_signal
        self.signals_received = 0
        self._original_sigint: Any = None
        self._original_sigterm: Any = None
        self._installed = False

    def _handler(self, signum: int, frame: FrameType | None) -> None:
        """Signal handler that cancels the token or forces exit."""
        self.signals_received += 1
        sig_name = (
            signal.Signals(signum).name if hasattr(signal, "Signals") else str(signum)
        )

        if self.signals_received == 1:
            logger.info(f"Signal {sig_name} received. Requesting cancellation...")
            if self.message_on_first_signal:
                # Print to stderr for visibility
                print(f"\n{self.message_on_first_signal}", file=sys.stderr)
            self.token.cancel()
        elif self.force_exit_on_second_signal:
            logger.warning(f"Second signal {sig_name} received. Forcing exit.")
            print("\nForce quitting...", file=sys.stderr)
            sys.exit(130)  # Standard exit code for Ctrl+C

    def install(self) -> None:
        """Install the signal handlers.

        This is called automatically when entering the context manager.
        """
        if self._installed:
            return

        # Save original handlers
        self._original_sigint = signal.signal(signal.SIGINT, self._handler)

        # SIGTERM might not be available on all platforms
        if hasattr(signal, "SIGTERM"):
            self._original_sigterm = signal.signal(signal.SIGTERM, self._handler)

        self._installed = True
        logger.debug("Signal handlers installed for graceful shutdown")

    def uninstall(self) -> None:
        """Restore the original signal handlers.

        This is called automatically when exiting the context manager.
        """
        if not self._installed:
            return

        # Restore original handlers
        if self._original_sigint is not None:
            signal.signal(signal.SIGINT, self._original_sigint)
            self._original_sigint = None

        if self._original_sigterm is not None and hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, self._original_sigterm)
            self._original_sigterm = None

        self._installed = False
        logger.debug("Signal handlers uninstalled")

    def __enter__(self) -> "SignalHandler":
        """Enter the context and install handlers."""
        self.install()
        return self

    def __exit__(
        self,
        exc_type: type | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> None:
        """Exit the context and restore handlers."""
        self.uninstall()

    def __repr__(self) -> str:
        status = "installed" if self._installed else "not installed"
        return f"SignalHandler({status}, signals_received={self.signals_received})"
