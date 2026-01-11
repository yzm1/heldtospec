from unittest.mock import Mock, call

import pytest

from quivra.resources import (
    CleanupPriority,
    CleanupRegistry,
    cleanup_registry,
    ensure_cleanup,
)


class TestCleanupRegistry:
    def setup_method(self):
        # Reset the cleanup_registry
        cleanup_registry._scopes = [{}]
        cleanup_registry._is_cleaning = False

    def test_singleton(self):
        reg1 = CleanupRegistry()
        reg2 = CleanupRegistry()
        assert reg1 is reg2

    def test_register_and_unregister(self):
        mock_cb = Mock()
        cleanup_registry.register("test_resource", mock_cb)

        # Access internals for verification
        assert "test_resource" in cleanup_registry._current_scope

        cleanup_registry.unregister("test_resource")
        assert "test_resource" not in cleanup_registry._current_scope

    def test_cleanup_priority_order(self):
        execution_order = []

        # register helpers
        def reg(name, prio):
            cleanup_registry.register(name, lambda: execution_order.append(name), prio)

        reg("normal", CleanupPriority.NORMAL)
        reg("critical", CleanupPriority.CRITICAL)
        reg("low", CleanupPriority.LOW)
        reg("high", CleanupPriority.HIGH)

        cleanup_registry.cleanup_all()

        assert execution_order == ["critical", "high", "normal", "low"]

    def test_cleanup_error_resilience(self):
        def failing_callback():
            raise RuntimeError("Cleanup failed!")

        success_list = []

        cleanup_registry.register("fail", failing_callback, CleanupPriority.HIGH)
        cleanup_registry.register(
            "success", lambda: success_list.append("ok"), CleanupPriority.NORMAL
        )

        cleanup_registry.cleanup_all()

        assert success_list == ["ok"]

    def test_overwrite_registration(self):
        mock1 = Mock()
        mock2 = Mock()

        cleanup_registry.register("res1", mock1)
        cleanup_registry.register("res1", mock2)  # Overwrite

        cleanup_registry.cleanup_all()

        mock1.assert_not_called()
        mock2.assert_called_once()

    def test_cleanup_scope(self):
        execution_order = []

        # Register global
        cleanup_registry.register(
            "global", lambda: execution_order.append("global"), CleanupPriority.LOW
        )

        with cleanup_registry.cleanup_scope():
            cleanup_registry.register(
                "scoped",
                lambda: execution_order.append("scoped"),
                CleanupPriority.NORMAL,
            )
            assert "scoped" in cleanup_registry._current_scope
            assert "global" not in cleanup_registry._current_scope  # Scope is isolated

        # Scoped should have run
        assert execution_order == ["scoped"]

        # Global should still be there
        assert "global" in cleanup_registry._current_scope  # We popped back to root

        cleanup_registry.cleanup_all()
        assert execution_order == ["scoped", "global"]

    def test_ensure_cleanup_decorator(self):
        execution_order = []

        @ensure_cleanup
        def my_func():
            cleanup_registry.register("inner", lambda: execution_order.append("inner"))

        my_func()
        assert execution_order == ["inner"]
        assert "inner" not in cleanup_registry._current_scope


class TestMemoryReclaim:
    def test_force_memory_reclaim(self):
        import gc

        from quivra.resources import force_memory_reclaim

        # Create a cycle to be collected
        a = []
        b = []
        a.append(b)
        b.append(a)
        del a
        del b

        # Disable automatic gc to rely on our function
        gc.disable()
        try:
            collected = force_memory_reclaim()
            assert collected >= 2  # At least a and b
        finally:
            gc.enable()
