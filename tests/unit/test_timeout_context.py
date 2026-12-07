# tests/unit/test_timeout_context.py
"""Unit tests for TimeoutContext and related classes."""

import threading
import time

import pytest

from heldtospec.timeout import (
    NullTimeoutContext,
    TimeoutContext,
    TimeoutExpiredError,
)


class TestTimeoutExpiredError:
    """Tests for TimeoutExpiredError exception."""

    def test_basic_error(self):
        """Test basic error creation."""
        error = TimeoutExpiredError(seconds=5.0)
        assert error.seconds == 5.0
        assert error.operation == ""
        assert "5.0s" in str(error)

    def test_error_with_operation(self):
        """Test error with operation name."""
        error = TimeoutExpiredError(seconds=10.0, operation="data processing")
        assert error.seconds == 10.0
        assert error.operation == "data processing"
        assert "data processing" in str(error)
        assert "10.0s" in str(error)

    def test_error_with_custom_message(self):
        """Test error with custom message overrides default."""
        error = TimeoutExpiredError(
            seconds=5.0,
            operation="test",
            message="Custom timeout message",
        )
        assert str(error) == "Custom timeout message"

    def test_error_is_exception(self):
        """Test that TimeoutExpiredError can be raised and caught."""
        with pytest.raises(TimeoutExpiredError) as exc_info:
            raise TimeoutExpiredError(seconds=3.0, operation="test")

        assert exc_info.value.seconds == 3.0


class TestTimeoutContext:
    """Tests for TimeoutContext class."""

    def test_creation_with_positive_timeout(self):
        """Test creating a timeout context with positive duration."""
        ctx = TimeoutContext(seconds=5.0)
        assert ctx.seconds == 5.0
        assert ctx.operation == ""

    def test_creation_with_operation(self):
        """Test creating a timeout context with operation name."""
        ctx = TimeoutContext(seconds=10.0, operation="data load")
        assert ctx.seconds == 10.0
        assert ctx.operation == "data load"

    def test_creation_with_zero_raises(self):
        """Test that zero timeout raises ValueError."""
        with pytest.raises(ValueError, match="positive"):
            TimeoutContext(seconds=0)

    def test_creation_with_negative_raises(self):
        """Test that negative timeout raises ValueError."""
        with pytest.raises(ValueError, match="positive"):
            TimeoutContext(seconds=-5.0)

    @pytest.mark.parametrize("seconds", [float("nan"), float("inf"), float("-inf")])
    def test_creation_with_non_finite_timeout_raises(self, seconds):
        with pytest.raises(ValueError, match="finite positive"):
            TimeoutContext(seconds=seconds)

    def test_context_manager_basic(self):
        """Test using timeout context as context manager."""
        ctx = TimeoutContext(seconds=10.0)

        with ctx:
            assert ctx.remaining > 0
            assert not ctx.is_expired

    def test_remaining_decreases(self):
        """Test that remaining time decreases over time."""
        ctx = TimeoutContext(seconds=2.0)

        with ctx:
            initial = ctx.remaining
            time.sleep(0.1)
            later = ctx.remaining

            assert later < initial
            assert later > 0

    def test_is_expired_after_timeout(self):
        """Test that is_expired returns True after timeout."""
        ctx = TimeoutContext(seconds=0.1)

        with ctx:
            time.sleep(0.15)
            assert ctx.is_expired

    def test_check_raises_when_expired(self):
        """Test that check() raises TimeoutExpiredError after expiry."""
        ctx = TimeoutContext(seconds=0.1, operation="test op")

        with ctx:
            time.sleep(0.15)

            with pytest.raises(TimeoutExpiredError) as exc_info:
                ctx.check()

            assert exc_info.value.seconds == 0.1
            assert exc_info.value.operation == "test op"

    def test_check_does_not_raise_before_expiry(self):
        """Test that check() does not raise before timeout."""
        ctx = TimeoutContext(seconds=10.0)

        with ctx:
            # Should not raise
            ctx.check()
            ctx.check()
            ctx.check()

    def test_remaining_zero_after_expiry(self):
        """Test that remaining returns 0 after expiry."""
        ctx = TimeoutContext(seconds=0.1)

        with ctx:
            time.sleep(0.15)
            assert ctx.remaining == 0.0

    def test_remaining_zero_outside_context(self):
        """Test remaining is 0 when not in context."""
        ctx = TimeoutContext(seconds=5.0)
        assert ctx.remaining == 0.0

    def test_is_expired_false_outside_context(self):
        """Test is_expired is False when not in context."""
        ctx = TimeoutContext(seconds=5.0)
        assert not ctx.is_expired

    def test_reuse_context(self):
        """Test that context can be reused."""
        ctx = TimeoutContext(seconds=0.1)

        # First use
        with ctx:
            time.sleep(0.15)
            assert ctx.is_expired

        # Second use - should reset
        with ctx:
            assert not ctx.is_expired
            assert ctx.remaining > 0

    def test_repr_active(self):
        """Test repr shows remaining time when active."""
        ctx = TimeoutContext(seconds=5.0)

        with ctx:
            repr_str = repr(ctx)
            assert "5.0s" in repr_str
            assert "remaining" in repr_str

    def test_repr_expired(self):
        """Test repr shows expired when timed out."""
        ctx = TimeoutContext(seconds=0.1)

        with ctx:
            time.sleep(0.15)
            repr_str = repr(ctx)
            assert "expired" in repr_str

    def test_thread_safety(self):
        """Test that timeout context is thread-safe."""
        ctx = TimeoutContext(seconds=1.0)
        results = []
        errors = []

        def check_timeout():
            try:
                for _ in range(100):
                    _ = ctx.is_expired
                    _ = ctx.remaining
                results.append(True)
            except Exception as e:
                errors.append(e)

        with ctx:
            threads = [threading.Thread(target=check_timeout) for _ in range(10)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

        assert len(errors) == 0
        assert len(results) == 10


class TestNullTimeoutContext:
    """Tests for NullTimeoutContext class."""

    def test_basic_usage(self):
        """Test basic usage as context manager."""
        ctx = NullTimeoutContext()

        with ctx:
            pass  # Should not raise

    def test_is_expired_always_false(self):
        """Test that is_expired is always False."""
        ctx = NullTimeoutContext()

        assert not ctx.is_expired

        with ctx:
            assert not ctx.is_expired
            time.sleep(0.1)
            assert not ctx.is_expired

    def test_remaining_is_infinite(self):
        """Test that remaining returns infinity."""
        ctx = NullTimeoutContext()

        assert ctx.remaining == float("inf")

        with ctx:
            assert ctx.remaining == float("inf")

    def test_check_never_raises(self):
        """Test that check() never raises."""
        ctx = NullTimeoutContext()

        with ctx:
            for _ in range(100):
                ctx.check()  # Should never raise

    def test_repr(self):
        """Test repr shows NullTimeoutContext."""
        ctx = NullTimeoutContext()
        assert repr(ctx) == "NullTimeoutContext()"

    def test_usable_as_default(self):
        """Test using NullTimeoutContext as default parameter."""

        def process_with_timeout(
            data: list,
            # Test subject is specifically NullTimeoutContext used as a default;
            # it's an immutable no-op sentinel, so this is safe here.
            timeout: TimeoutContext | NullTimeoutContext = NullTimeoutContext(),  # noqa: B008
        ) -> int:
            result = 0
            with timeout:
                for item in data:
                    timeout.check()
                    result += item
            return result

        # Works without timeout
        assert process_with_timeout([1, 2, 3]) == 6

        # Works with timeout
        ctx = TimeoutContext(seconds=10.0)
        assert process_with_timeout([1, 2, 3], timeout=ctx) == 6


class TestTimeoutIntegration:
    """Integration tests for timeout functionality."""

    def test_timeout_in_loop(self):
        """Test timeout check in a loop."""
        ctx = TimeoutContext(seconds=0.2, operation="loop processing")
        iterations = 0

        with pytest.raises(TimeoutExpiredError):
            with ctx:
                while True:
                    ctx.check()
                    time.sleep(0.05)
                    iterations += 1

        # At least one iteration: the first check runs at once. Not two, since
        # a 50 ms sleep can take 150 ms on a loaded machine; that failed under
        # xdist. At most five, since five sleeps already exceed the budget.
        assert 1 <= iterations <= 5

    def test_fast_operation_no_timeout(self):
        """Test that fast operations complete without timeout."""
        ctx = TimeoutContext(seconds=5.0)

        with ctx:
            result = sum(range(1000))
            ctx.check()

        assert result == 499500

    def test_nested_contexts(self):
        """Test nested timeout contexts (outer, then inner)."""
        outer = TimeoutContext(seconds=5.0, operation="outer")
        inner = TimeoutContext(seconds=0.1, operation="inner")

        with outer:
            with pytest.raises(TimeoutExpiredError) as exc_info:
                with inner:
                    time.sleep(0.15)
                    inner.check()

            # Inner timed out, but outer should still be valid
            assert not outer.is_expired
            assert exc_info.value.operation == "inner"

    def test_timeout_vs_null_context_behavior(self):
        """Test that TimeoutContext and NullTimeoutContext have same interface."""
        timeout_ctx: TimeoutContext | NullTimeoutContext

        for timeout_ctx in [TimeoutContext(seconds=10.0), NullTimeoutContext()]:
            with timeout_ctx:
                # All these should work on both
                _ = timeout_ctx.is_expired
                _ = timeout_ctx.remaining
                timeout_ctx.check()
