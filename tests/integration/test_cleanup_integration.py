import os
import signal
import threading
import time

import pytest

from quivra.resources import (
    CleanupPriority,
    ManagedTempFile,
    cleanup_registry,
    ensure_cleanup,
)


@pytest.mark.integration
class TestCleanupIntegration:
    def setup_method(self):
        cleanup_registry._scopes = [{}]
        cleanup_registry._is_cleaning = False

    def test_pipeline_flow_cleanup(self):
        """Simulate a pipeline step with cleanup scope."""

        path_check = ""

        @ensure_cleanup
        def pipeline_step():
            nonlocal path_check
            # Create a managed temp file
            # Explicitly managed resources inside a step
            f = ManagedTempFile(mode="w")
            f.write("pipeline data")
            path_check = f.path
            return f.path

        step_path = pipeline_step()

        # When function returns, scope exits, file should be gone
        assert not os.path.exists(step_path)
        assert path_check == step_path

    def test_signal_cleanup_simulation(self):
        """
        Simulate signal handling.
        We can't easily send actual SIGINT to self in a test runner without risk,
        so we invoke the cleanup directly as the handler would.
        """
        cleanup_registry.install_signal_handlers()

        # Create resource
        f = ManagedTempFile(priority=CleanupPriority.HIGH)
        path = f.path
        assert os.path.exists(path)

        # Simulate cleanup trigger
        cleanup_registry.cleanup_all()

        assert not os.path.exists(path)

    def test_nested_scopes(self):
        """Test nested cleanup scopes."""
        events = []

        cleanup_registry.register(
            "outer", lambda: events.append("outer"), CleanupPriority.LOW
        )

        with cleanup_registry.cleanup_scope():
            cleanup_registry.register(
                "middle", lambda: events.append("middle"), CleanupPriority.NORMAL
            )

            with cleanup_registry.cleanup_scope():
                cleanup_registry.register(
                    "inner", lambda: events.append("inner"), CleanupPriority.HIGH
                )

            # Inner should have run
            assert "inner" in events
            assert "middle" not in events

        # Middle should have run
        assert "middle" in events
        assert "outer" not in events

        cleanup_registry.cleanup_all()
        assert "outer" in events
        assert events == ["inner", "middle", "outer"]
