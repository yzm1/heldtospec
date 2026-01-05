# tests/unit/test_cancellation_token.py
"""Unit tests for CancellationToken."""

import threading
import time

import pytest

from quivra.cancellation import CancellationToken, OperationCancelledError


class TestCancellationToken:
    """Tests for the CancellationToken class."""

    def test_initial_state_not_cancelled(self):
        """Token should not be cancelled when created."""
        token = CancellationToken()
        assert not token.is_cancelled
        assert bool(token) is True

    def test_cancel_sets_flag(self):
        """Calling cancel() should set is_cancelled to True."""
        token = CancellationToken()
        token.cancel()
        assert token.is_cancelled
        assert bool(token) is False

    def test_cancel_is_idempotent(self):
        """Calling cancel() multiple times should have no additional effect."""
        token = CancellationToken()
        token.cancel()
        token.cancel()
        token.cancel()
        assert token.is_cancelled

    def test_raise_if_cancelled_does_nothing_when_not_cancelled(self):
        """raise_if_cancelled should not raise when token is not cancelled."""
        token = CancellationToken()
        token.raise_if_cancelled()  # Should not raise

    def test_raise_if_cancelled_raises_when_cancelled(self):
        """raise_if_cancelled should raise OperationCancelledError when cancelled."""
        token = CancellationToken()
        token.cancel()
        with pytest.raises(OperationCancelledError) as exc_info:
            token.raise_if_cancelled()
        assert "Operation was cancelled" in str(exc_info.value)

    def test_raise_if_cancelled_custom_message(self):
        """raise_if_cancelled should use custom message."""
        token = CancellationToken()
        token.cancel()
        with pytest.raises(OperationCancelledError) as exc_info:
            token.raise_if_cancelled("Custom cancellation message")
        assert "Custom cancellation message" in str(exc_info.value)

    def test_on_cancel_callback_invoked(self):
        """Callback registered with on_cancel should be invoked when cancelled."""
        token = CancellationToken()
        called = []
        token.on_cancel(lambda: called.append(True))

        assert len(called) == 0
        token.cancel()
        assert len(called) == 1

    def test_on_cancel_multiple_callbacks(self):
        """Multiple callbacks should all be invoked."""
        token = CancellationToken()
        results = []
        token.on_cancel(lambda: results.append(1))
        token.on_cancel(lambda: results.append(2))
        token.on_cancel(lambda: results.append(3))

        token.cancel()
        assert results == [1, 2, 3]

    def test_on_cancel_immediate_when_already_cancelled(self):
        """Callback registered after cancellation should be invoked immediately."""
        token = CancellationToken()
        token.cancel()

        called = []
        token.on_cancel(lambda: called.append(True))
        assert len(called) == 1

    def test_on_cancel_callback_error_doesnt_prevent_cancellation(self):
        """Callback errors should not prevent cancellation or other callbacks."""
        token = CancellationToken()
        results = []
        token.on_cancel(lambda: results.append(1))
        token.on_cancel(lambda: (_ for _ in ()).throw(ValueError("oops")))
        token.on_cancel(lambda: results.append(3))

        token.cancel()
        assert 1 in results
        assert 3 in results
        assert token.is_cancelled

    def test_reset_clears_cancelled_state(self):
        """reset() should clear the cancelled flag."""
        token = CancellationToken()
        token.cancel()
        assert token.is_cancelled

        token.reset()
        assert not token.is_cancelled

    def test_reset_clears_callbacks(self):
        """reset() should clear registered callbacks."""
        token = CancellationToken()
        called = []
        token.on_cancel(lambda: called.append(True))

        token.reset()
        token.cancel()
        # Original callback should not have been invoked
        assert len(called) == 0

    def test_repr_active(self):
        """repr should show 'active' when not cancelled."""
        token = CancellationToken()
        assert "active" in repr(token)

    def test_repr_cancelled(self):
        """repr should show 'cancelled' when cancelled."""
        token = CancellationToken()
        token.cancel()
        assert "cancelled" in repr(token)

    def test_thread_safety_cancel_from_another_thread(self):
        """Token should be safely cancellable from another thread."""
        token = CancellationToken()

        def cancel_after_delay():
            time.sleep(0.05)
            token.cancel()

        thread = threading.Thread(target=cancel_after_delay)
        thread.start()

        # Wait for cancellation
        for _ in range(100):
            if token.is_cancelled:
                break
            time.sleep(0.01)

        thread.join()
        assert token.is_cancelled

    def test_cooperative_cancellation_pattern(self):
        """Demonstrate cooperative cancellation in a loop."""
        token = CancellationToken()
        iterations = []

        def worker():
            for i in range(1000):
                if token.is_cancelled:
                    break
                iterations.append(i)
                time.sleep(0.001)

        # Start worker in another thread
        thread = threading.Thread(target=worker)
        thread.start()

        # Cancel after a short delay
        time.sleep(0.02)
        token.cancel()
        thread.join()

        # Worker should have stopped early
        assert len(iterations) < 1000


class TestOperationCancelledError:
    """Tests for the OperationCancelledError exception."""

    def test_default_message(self):
        """Should have a sensible default message."""
        error = OperationCancelledError()
        assert "cancelled" in str(error).lower()

    def test_custom_message(self):
        """Should accept a custom message."""
        error = OperationCancelledError("Custom error message")
        assert "Custom error message" in str(error)
        assert error.message == "Custom error message"

    def test_is_exception(self):
        """Should be raiseable and catchable."""
        with pytest.raises(OperationCancelledError):
            raise OperationCancelledError("test")
