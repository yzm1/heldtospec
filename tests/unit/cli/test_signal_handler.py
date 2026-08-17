# tests/unit/cli/test_signal_handler.py
"""Unit tests for CLI SignalHandler."""

import signal
import sys
from unittest.mock import MagicMock, patch

import pytest

from quivra.cancellation import CancellationToken
from quivra.cli.signals import SignalHandler


class TestSignalHandler:
    """Tests for SignalHandler class."""

    def test_creation(self):
        """Test creating a signal handler."""
        token = CancellationToken()
        handler = SignalHandler(token)

        assert handler.token is token
        assert handler.signals_received == 0
        assert not handler._installed

    def test_install_and_uninstall(self):
        """Test installing and uninstalling handlers."""
        token = CancellationToken()
        handler = SignalHandler(token)

        # Get original handler
        original = signal.getsignal(signal.SIGINT)

        handler.install()
        assert handler._installed
        # Handler should be different now
        assert signal.getsignal(signal.SIGINT) is not original

        handler.uninstall()
        assert not handler._installed
        # Original should be restored
        assert signal.getsignal(signal.SIGINT) is original

    def test_context_manager(self):
        """Test using handler as context manager."""
        token = CancellationToken()
        original = signal.getsignal(signal.SIGINT)

        with SignalHandler(token) as handler:
            assert handler._installed
            assert signal.getsignal(signal.SIGINT) is not original

        assert not handler._installed
        assert signal.getsignal(signal.SIGINT) is original

    def test_first_signal_cancels_token(self):
        """Test that first signal cancels the token."""
        token = CancellationToken()
        handler = SignalHandler(token, message_on_first_signal="")

        with handler:
            assert not token.is_cancelled

            # Simulate receiving SIGINT
            handler._handler(signal.SIGINT, None)

            assert token.is_cancelled
            assert handler.signals_received == 1

    def test_second_signal_force_exit(self):
        """Test that second signal forces exit."""
        token = CancellationToken()
        handler = SignalHandler(token, message_on_first_signal="")

        with handler:
            # First signal
            handler._handler(signal.SIGINT, None)
            assert handler.signals_received == 1

            # Second signal should exit
            with pytest.raises(SystemExit) as exc_info:
                handler._handler(signal.SIGINT, None)

            assert exc_info.value.code == 130

    def test_disable_force_exit(self):
        """Test disabling force exit on second signal."""
        token = CancellationToken()
        handler = SignalHandler(
            token,
            force_exit_on_second_signal=False,
            message_on_first_signal="",
        )

        with handler:
            # Both signals should just cancel, not exit
            handler._handler(signal.SIGINT, None)
            handler._handler(signal.SIGINT, None)

            assert handler.signals_received == 2
            assert token.is_cancelled
            # No SystemExit raised

    def test_custom_message(self, capsys):
        """Test custom message on first signal."""
        token = CancellationToken()
        custom_msg = "Custom cancellation message"
        handler = SignalHandler(token, message_on_first_signal=custom_msg)

        with handler:
            handler._handler(signal.SIGINT, None)

        assert custom_msg in capsys.readouterr().err

    def test_repr(self):
        """Test repr shows handler state."""
        token = CancellationToken()
        handler = SignalHandler(token)

        assert "not installed" in repr(handler)
        assert "signals_received=0" in repr(handler)

        with handler:
            handler._handler(signal.SIGINT, None)
            assert "installed" in repr(handler)
            assert "signals_received=1" in repr(handler)

    def test_double_install(self):
        """Test that double install is safe."""
        token = CancellationToken()
        handler = SignalHandler(token)

        handler.install()
        first_handler = signal.getsignal(signal.SIGINT)

        handler.install()  # Should be no-op
        second_handler = signal.getsignal(signal.SIGINT)

        assert first_handler is second_handler
        handler.uninstall()

    def test_double_uninstall(self):
        """Test that double uninstall is safe."""
        token = CancellationToken()
        handler = SignalHandler(token)

        handler.install()
        handler.uninstall()
        handler.uninstall()  # Should be no-op

        assert not handler._installed


class TestSignalHandlerIntegration:
    """Integration tests for signal handling."""

    def test_with_cancellation_flow(self):
        """Test complete flow with cancellation token."""
        token = CancellationToken()
        results = []

        def on_cancel():
            results.append("cancelled")

        token.on_cancel(on_cancel)

        handler = SignalHandler(token, message_on_first_signal="")

        with handler:
            # Simulate work that would check for cancellation
            for i in range(5):
                if token.is_cancelled:
                    break
                results.append(i)

                # Simulate signal at iteration 2
                if i == 2:
                    handler._handler(signal.SIGINT, None)

        # Should have done 0, 1, 2 then been cancelled
        assert results == [0, 1, 2, "cancelled"]


# --- Added by the cli/signals.py audit ------------------------------------
#
# uninstall() guarded restoration with `if self._original_sigint is not None`,
# which conflates "nothing was saved" with "the saved handler was None".
# signal.signal() returns None when the previous handler was not installed
# from Python, and in that case restoration was skipped while `_installed` was
# still cleared - so our handler stayed live past the context manager, and the
# next install() would save *our* handler as the original.


class TestHandlerIsAlwaysRestored:
    def test_a_saved_none_does_not_leak_our_handler(self):
        """signal.signal() returns None for a handler set outside Python."""
        import signal as signal_mod

        from quivra.cancellation import CancellationToken
        from quivra.cli.signals import SignalHandler

        original = signal_mod.getsignal(signal_mod.SIGINT)
        try:
            handler = SignalHandler(CancellationToken())
            handler.install()
            handler._original_sigint = None
            handler._original_sigterm = None
            handler.uninstall()

            after = signal_mod.getsignal(signal_mod.SIGINT)
            assert not hasattr(after, "__self__"), (
                "our bound handler is still installed after uninstall()"
            )
            assert after == signal_mod.SIG_DFL
        finally:
            signal_mod.signal(signal_mod.SIGINT, original)

    def test_an_ordinary_handler_is_restored_exactly(self):
        import signal as signal_mod

        from quivra.cancellation import CancellationToken
        from quivra.cli.signals import SignalHandler

        original = signal_mod.getsignal(signal_mod.SIGINT)
        try:
            signal_mod.signal(signal_mod.SIGINT, signal_mod.SIG_IGN)
            before = signal_mod.getsignal(signal_mod.SIGINT)
            with SignalHandler(CancellationToken()):
                pass
            assert signal_mod.getsignal(signal_mod.SIGINT) == before
        finally:
            signal_mod.signal(signal_mod.SIGINT, original)

    def test_nested_install_does_not_capture_our_own_handler(self):
        """The consequence of the leak: the next install saves our handler."""
        import signal as signal_mod

        from quivra.cancellation import CancellationToken
        from quivra.cli.signals import SignalHandler

        original = signal_mod.getsignal(signal_mod.SIGINT)
        try:
            signal_mod.signal(signal_mod.SIGINT, signal_mod.SIG_DFL)
            with SignalHandler(CancellationToken()):
                pass
            with SignalHandler(CancellationToken()):
                pass
            assert signal_mod.getsignal(signal_mod.SIGINT) == signal_mod.SIG_DFL
        finally:
            signal_mod.signal(signal_mod.SIGINT, original)


def test_the_documented_token_method_exists():
    """The class docstring told users to call `token.check()`, which is not
    a method on CancellationToken - the example would AttributeError."""
    import inspect

    from quivra.cancellation import CancellationToken
    from quivra.cli.signals import SignalHandler

    assert not hasattr(CancellationToken, "check")
    assert hasattr(CancellationToken, "raise_if_cancelled")
    assert "token.check()" not in inspect.getsource(SignalHandler)
