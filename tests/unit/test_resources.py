import pytest
from unittest.mock import Mock, call
from quivra.resources import CleanupRegistry, CleanupPriority, registry, ensure_cleanup

class TestCleanupRegistry:
    def setup_method(self):
        # Reset the registry
        registry._scopes = [{}]
        registry._is_cleaning = False

    def test_singleton(self):
        reg1 = CleanupRegistry()
        reg2 = CleanupRegistry()
        assert reg1 is reg2

    def test_register_and_unregister(self):
        mock_cb = Mock()
        registry.register("test_resource", mock_cb)
        
        # Access internals for verification
        assert "test_resource" in registry._current_scope
        
        registry.unregister("test_resource")
        assert "test_resource" not in registry._current_scope

    def test_cleanup_priority_order(self):
        execution_order = []
        
        # register helpers
        def reg(name, prio):
            registry.register(name, lambda: execution_order.append(name), prio)
            
        reg("normal", CleanupPriority.NORMAL)
        reg("critical", CleanupPriority.CRITICAL)
        reg("low", CleanupPriority.LOW)
        reg("high", CleanupPriority.HIGH)
        
        registry.cleanup_all()
        
        assert execution_order == ["critical", "high", "normal", "low"]

    def test_cleanup_error_resilience(self):
        def failing_callback():
            raise RuntimeError("Cleanup failed!")
            
        success_list = []
        
        registry.register("fail", failing_callback, CleanupPriority.HIGH)
        registry.register("success", lambda: success_list.append("ok"), CleanupPriority.NORMAL)
        
        registry.cleanup_all()
        
        assert success_list == ["ok"]

    def test_overwrite_registration(self):
        mock1 = Mock()
        mock2 = Mock()
        
        registry.register("res1", mock1)
        registry.register("res1", mock2) # Overwrite
        
        registry.cleanup_all()
        
        mock1.assert_not_called()
        mock2.assert_called_once()
        
    def test_cleanup_scope(self):
        execution_order = []
        
        # Register global
        registry.register("global", lambda: execution_order.append("global"), CleanupPriority.LOW)
        
        with registry.cleanup_scope():
            registry.register("scoped", lambda: execution_order.append("scoped"), CleanupPriority.NORMAL)
            assert "scoped" in registry._current_scope
            assert "global" not in registry._current_scope # Scope is isolated
            
        # Scoped should have run
        assert execution_order == ["scoped"]
        
        # Global should still be there
        assert "global" in registry._current_scope # We popped back to root
        
        registry.cleanup_all()
        assert execution_order == ["scoped", "global"]

    def test_ensure_cleanup_decorator(self):
        execution_order = []
        
        @ensure_cleanup
        def my_func():
            registry.register("inner", lambda: execution_order.append("inner"))
            
        my_func()
        assert execution_order == ["inner"]
        assert "inner" not in registry._current_scope
