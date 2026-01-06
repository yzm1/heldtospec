from unittest.mock import Mock, call

import pytest

from quivra.resources import CleanupPriority, CleanupRegistry, registry


class TestCleanupRegistry:
    def setup_method(self):
        # Reset the registry for each test
        # Since it's a singleton, we need to be careful.
        # We can just access the _entries dict and clear it.
        # Or instantiate a new one if it wasn't a singleton, but it is.
        # Let's just clear the entries.
        registry._entries.clear()
        registry._is_cleaning = False

    def test_singleton(self):
        reg1 = CleanupRegistry()
        reg2 = CleanupRegistry()
        assert reg1 is reg2

    def test_register_and_unregister(self):
        mock_cb = Mock()
        registry.register("test_resource", mock_cb)

        assert "test_resource" in registry._entries

        registry.unregister("test_resource")
        assert "test_resource" not in registry._entries

    def test_cleanup_priority_order(self):
        # Setup mocks
        mock_low = Mock()
        mock_normal = Mock()
        mock_high = Mock()
        mock_critical = Mock()

        # Register in mixed order
        registry.register("normal", mock_normal, CleanupPriority.NORMAL)
        registry.register("critical", mock_critical, CleanupPriority.CRITICAL)
        registry.register("low", mock_low, CleanupPriority.LOW)
        registry.register("high", mock_high, CleanupPriority.HIGH)

        # Execute cleanup
        registry.cleanup_all()

        # Verify execution order via call_args_list doesn't work easily across different mocks unless we use a manager
        # Or checking timestamp, but that's flaky.
        # Alternatively, append to a list in the callback.

        execution_order = []

        registry._entries.clear()
        registry._is_cleaning = False

        registry.register(
            "normal", lambda: execution_order.append("normal"), CleanupPriority.NORMAL
        )
        registry.register(
            "critical",
            lambda: execution_order.append("critical"),
            CleanupPriority.CRITICAL,
        )
        registry.register(
            "low", lambda: execution_order.append("low"), CleanupPriority.LOW
        )
        registry.register(
            "high", lambda: execution_order.append("high"), CleanupPriority.HIGH
        )

        registry.cleanup_all()

        assert execution_order == ["critical", "high", "normal", "low"]

    def test_cleanup_error_resilience(self):
        """Ensure one failing cleanup doesn't stop others."""

        def failing_callback():
            raise RuntimeError("Cleanup failed!")

        success_list = []

        registry.register("fail", failing_callback, CleanupPriority.HIGH)
        registry.register(
            "success", lambda: success_list.append("ok"), CleanupPriority.NORMAL
        )

        # Should not raise exception
        registry.cleanup_all()

        assert success_list == ["ok"]

    def test_overwrite_registration(self):
        mock1 = Mock()
        mock2 = Mock()

        registry.register("res1", mock1)
        registry.register("res1", mock2)  # Overwrite

        registry.cleanup_all()

        mock1.assert_not_called()
        mock2.assert_called_once()

from quivra.resources import ManagedResource

class TestManagedResource:
    class SimpleResource(ManagedResource):
        def __init__(self, name, priority=CleanupPriority.NORMAL):
            self.cleaned = False
            super().__init__(name, priority)

        def cleanup(self):
            self.cleaned = True

    def setup_method(self):
        registry._entries.clear()
        registry._is_cleaning = False

    def test_auto_registration(self):
        res = self.SimpleResource("r1")
        assert "r1" in registry._entries
        
    def test_manual_close(self):
        res = self.SimpleResource("r1")
        res.close()
        assert res.cleaned
        assert "r1" not in registry._entries

    def test_context_manager(self):
        with self.SimpleResource("r1") as res:
            assert "r1" in registry._entries
        
        assert res.cleaned
        assert "r1" not in registry._entries

    def test_atexit_cleanup(self):
        res = self.SimpleResource("r1")
        # Simulate atexit
        registry.cleanup_all()
        assert res.cleaned
        # After atexit, registry should be clear
        assert "r1" not in registry._entries
