# src/lydite/cli/signals.py
"""Signal handling for CLI commands.

This module provides a SignalHandler that translates Unix signals (SIGINT, SIGTERM)
into CancellationToken cancellation. This allows CLI commands to gracefully
handle interrupts like Ctrl+C.

Example usage:
    from lydite.cancellation import CancellationToken
    from lydite.cli.signals import SignalHandler

    token = CancellationToken()
    with SignalHandler(token):
        # Run long operation that checks token.is_cancelled
        run_analysis(df, cancellation_token=token)
"""

import contextlib
import os
import signal
import sys
from types import FrameType
from typing import Any

from ..cancellation import CancellationToken
from ..log import logger

#: The raw stderr descriptor. Held as a constant rather than calling
#: `sys.stderr.fileno()` inside the handler, which would be another
#: Python-level call on an object that may be mid-write.
STDERR_FILENO = 2

#: Distinguishes "no handler saved yet" from "the saved handler was None".
_NOT_SAVED = object()


def _restore(signum: int, saved: Any) -> Any:
    """Put back a saved signal handler, and report nothing saved.

    `signal.signal()` will not accept None, so a saved None - meaning the
    previous handler came from outside Python - is restored as SIG_DFL, which
    is the closest thing we can reinstate.
    """
    if saved is _NOT_SAVED:
        return _NOT_SAVED
    signal.signal(signum, signal.SIG_DFL if saved is None else saved)
    return _NOT_SAVED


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
                # raise_if_cancelled(), not check(): the latter has never
                # existed on CancellationToken.
                token.raise_if_cancelled()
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
        self._original_sigint: Any = _NOT_SAVED
        self._original_sigterm: Any = _NOT_SAVED
        self._installed = False

    @staticmethod
    def _say(text: str) -> None:
        """Write to stderr in a way a signal handler may safely use.

        `print(..., file=sys.stderr)` is not safe here. A handler runs in the
        main thread between bytecodes, so it can interrupt that same thread
        mid-write -- and Python raises rather than deadlocking:

            RuntimeError: reentrant call inside <_io.BufferedWriter name='<stderr>'>

        Which is exactly what happened. A second Ctrl-C landing while the run
        was inside `logging`'s own `emit()` raised that from the `print`, so
        the `sys.exit(130)` on the next line never ran and the process left
        by its ordinary cancellation path with exit 9. The documented escape
        hatch silently did nothing, about one run in fifteen under load.

        `os.write` on the raw descriptor takes no Python-level lock, so it
        cannot reenter. Failures are swallowed: a handler that raises while
        announcing itself is worse than one that stays quiet, and there is
        nowhere useful to report to.
        """
        with contextlib.suppress(Exception):  # stderr closed, full, or gone
            os.write(STDERR_FILENO, text.encode("utf-8", "replace"))

    def _handler(self, signum: int, frame: FrameType | None) -> None:
        """Signal handler that cancels the token or forces exit.

        The state change comes first in both branches, deliberately. The
        original order announced the signal and *then* acted, so a reentrant
        write raised before `token.cancel()` was reached -- a first Ctrl-C
        arriving during a log write cancelled nothing at all, which is the
        same defect as the forced-quit one and quieter.

        `logging` is not called from here for the same reason. Its handlers
        acquire locks and write through buffered streams, neither of which a
        signal handler may do safely. The text of both messages is unchanged,
        so anything watching for them still sees them.
        """
        self.signals_received += 1
        sig_name = (
            signal.Signals(signum).name if hasattr(signal, "Signals") else str(signum)
        )

        if self.signals_received == 1:
            self.token.cancel()
            self._say(f"Signal {sig_name} received. Requesting cancellation...\n")
            if self.message_on_first_signal:
                self._say(f"\n{self.message_on_first_signal}\n")
        elif self.force_exit_on_second_signal:
            self._say(f"Second signal {sig_name} received. Forcing exit.\n")
            self._say("\nForce quitting...\n")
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

        # The guard here used to be `if self._original_sigint is not None`,
        # which conflates "nothing was saved" with "the saved handler was
        # None". `signal.signal()` returns None when the previous handler was
        # not installed from Python - a C extension, say - and in that case
        # restoration was skipped while `_installed` was still set to False.
        # Our handler stayed live past the context manager, and the next
        # install() would then save *our* handler as the original.
        self._original_sigint = _restore(signal.SIGINT, self._original_sigint)
        if hasattr(signal, "SIGTERM"):
            self._original_sigterm = _restore(signal.SIGTERM, self._original_sigterm)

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
