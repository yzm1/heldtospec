# tests/unit/test_cancellation_token.py
"""Unit tests for CancellationToken."""

import threading
import time

import pytest

import heldtospec
from heldtospec.cancellation import CancellationToken, OperationCancelledError
from heldtospec.errors import HeldToSpecError
from heldtospec.retry import RetryPolicy, execute_with_retry


class TestCancellationToken:
    """Tests for the CancellationToken class."""

    def test_initial_state_not_cancelled(self):
        """Token should not be cancelled when created."""
        token = CancellationToken()
        assert not token.is_cancelled
        assert bool(token) is True

    def test_cancel_sets_flag(self):
        """Calling cancel() should set is_cancelled to True.

        This asserted `bool(token) is False` after cancelling, which encoded
        the defect rather than a requirement: `__bool__` returned
        `not is_cancelled`, so every `if cancellation_token:` guard in the
        codebase skipped its `raise_if_cancelled()` call precisely when the
        token had been cancelled. A token is a token whether or not it has
        been cancelled; ask `is_cancelled` for that.
        """
        token = CancellationToken()
        token.cancel()
        assert token.is_cancelled
        assert bool(token) is True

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


# --- Added by the cancellation/ audit -------------------------------------
#
# `__bool__` returned `not is_cancelled`, so a cancelled token was falsy and
# every `if cancellation_token: cancellation_token.raise_if_cancelled()` guard
# in the codebase was skipped exactly when cancellation had happened. A
# pipeline handed an already-cancelled token ran all its tasks to completion.
#
# `cancellation/token.py` also declared a second OperationCancelledError
# alongside the one in errors.py, so the exported class users are told to
# catch was not the class raise_if_cancelled() raised - and the duplicate sat
# outside the HeldToSpecError hierarchy, slipping past retry._NEVER_RETRY too.
#
# `on_cancel` invoked its callback while holding a non-reentrant Lock.


class TestOneExceptionClass:
    def test_the_package_and_errors_module_agree(self):
        import heldtospec.errors

        assert OperationCancelledError is heldtospec.errors.OperationCancelledError
        assert OperationCancelledError is heldtospec.OperationCancelledError

    def test_a_cancellation_is_a_heldtospec_error(self):
        assert issubclass(OperationCancelledError, HeldToSpecError)

    def test_raise_if_cancelled_raises_the_exported_class(self):
        token = CancellationToken()
        token.cancel()
        with pytest.raises(heldtospec.OperationCancelledError):
            token.raise_if_cancelled()

    def test_a_cancellation_is_catchable_as_heldtospec_error(self):
        """What `heldtospec.stable`'s `except HeldToSpecError:` promises."""
        token = CancellationToken()
        token.cancel()
        with pytest.raises(HeldToSpecError):
            token.raise_if_cancelled()


class TestTruthiness:
    def test_a_cancelled_token_is_still_truthy(self):
        """`if token:` must mean "a token was supplied", not "not cancelled"."""
        token = CancellationToken()
        token.cancel()
        assert bool(token) is True

    def test_the_guard_idiom_used_across_the_codebase_fires(self):
        """The exact five-call-site pattern, asserted directly."""
        token = CancellationToken()
        token.cancel()

        fired = False
        if token:
            try:
                token.raise_if_cancelled()
            except OperationCancelledError:
                fired = True
        assert fired, "`if token: token.raise_if_cancelled()` did not fire"

    def test_an_absent_token_still_skips_the_guard(self):
        """The other half - None must remain falsy."""
        token = None
        assert not token


class TestNotRetried:
    def test_a_token_cancellation_is_not_retried(self):
        token = CancellationToken()
        token.cancel()
        calls = []

        def work():
            calls.append(1)
            token.raise_if_cancelled()

        with pytest.raises(OperationCancelledError):
            execute_with_retry(
                work, RetryPolicy(max_attempts=3, initial_delay=0.01, jitter=False)
            )
        assert len(calls) == 1, f"cancellation retried {len(calls)} times"


class TestOnCancel:
    def test_registering_on_a_cancelled_token_does_not_deadlock(self):
        token = CancellationToken()
        token.cancel()
        seen = []

        thread = threading.Thread(
            target=lambda: token.on_cancel(lambda: seen.append(token.is_cancelled)),
            daemon=True,
        )
        thread.start()
        thread.join(timeout=5)

        assert not thread.is_alive(), "on_cancel deadlocked on its own lock"
        assert seen == [True]

    def test_callbacks_fire_on_cancel(self):
        token = CancellationToken()
        seen = []
        token.on_cancel(lambda: seen.append("fired"))
        assert seen == []
        token.cancel()
        assert seen == ["fired"]

    def test_a_raising_callback_does_not_break_cancel(self):
        token = CancellationToken()
        seen = []
        token.on_cancel(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
        token.on_cancel(lambda: seen.append("second"))
        token.cancel()
        assert token.is_cancelled
        assert seen == ["second"], "a failing callback blocked the others"


class TestEndToEnd:
    def test_a_cancelled_token_stops_the_pipeline(self, tmp_path, monkeypatch):
        """The headline defect: this ran all five tasks to completion."""
        import polars as pl

        from heldtospec.config import RootConfig
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.pipeline_executor import PipelineExecutor

        discover_and_load_all_metrics()
        monkeypatch.chdir(tmp_path)
        pl.DataFrame({"a": list(range(50))}).write_csv(tmp_path / "d.csv")

        cfg = RootConfig.model_validate(
            {
                "sources": [
                    {"name": "d", "files": [{"alias": "main", "path": "d.csv"}]}
                ],
                "validate": [
                    {
                        "name": f"t{i}",
                        "dataset": "d",
                        "scope": "table",
                        "checks": ["row_count"],
                    }
                    for i in range(5)
                ],
            }
        )

        token = CancellationToken()
        token.cancel()
        with pytest.raises(OperationCancelledError):
            PipelineExecutor().execute(cfg, cancellation_token=token)

    def test_an_uncancelled_pipeline_still_runs(self, tmp_path, monkeypatch):
        """The risk of this fix is cancelling runs that were never cancelled."""
        import polars as pl

        from heldtospec.config import RootConfig
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.pipeline_executor import PipelineExecutor

        discover_and_load_all_metrics()
        monkeypatch.chdir(tmp_path)
        pl.DataFrame({"a": list(range(50))}).write_csv(tmp_path / "d.csv")

        cfg = RootConfig.model_validate(
            {
                "sources": [
                    {"name": "d", "files": [{"alias": "main", "path": "d.csv"}]}
                ],
                "validate": [
                    {
                        "name": "t0",
                        "dataset": "d",
                        "scope": "table",
                        "checks": ["row_count"],
                    }
                ],
            }
        )
        result = PipelineExecutor().execute(cfg, cancellation_token=CancellationToken())
        assert len(result.tasks) == 1
