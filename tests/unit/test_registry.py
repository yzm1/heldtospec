# --- tests/unit/test_registry.py ---
# tests/unit/test_registry.py
import logging

import polars as pl
import pytest

# FIXED: Use correct relative import path
from quivra import registry
from quivra.errors import ConfigError, MetricError


@pytest.fixture(autouse=True)
def clear_registry_fixture():
    registry._REGISTRY.clear()


def test_register_class():
    @registry.register
    class MyMetric:
        name = "my_metric_class"

        def __call__(self, _df):
            return 1

    assert "my_metric_class" in registry.get_all_metrics()
    assert callable(registry.metric("my_metric_class"))


def test_register_function():
    @registry.register
    def my_func_metric(_df):
        return 2

    assert "my_func_metric" in registry.get_all_metrics()
    assert callable(registry.metric("my_func_metric"))


def test_register_function_with_dot_name():
    def metric_to_register(_df):
        return 3

    metric_to_register.name = "dot_name_metric"
    registry.register(metric_to_register)
    assert "dot_name_metric" in registry.get_all_metrics()
    assert callable(registry.metric("dot_name_metric"))


def test_register_not_callable():
    class NotCallable:
        name = "not_callable"

    with pytest.raises(ConfigError, match="must be callable"):
        registry.register(NotCallable)


def test_metric_not_found():
    with pytest.raises(ConfigError, match="Metric 'unknown' not found"):
        registry.metric("unknown")


def test_wrapper_success(caplog):
    @registry.register
    def success_metric(_df):
        return 10

    # Ensure the logger is configured to capture debug-level logs
    # FIXED: Explicitly get the 'quivra' logger
    target_logger = logging.getLogger("quivra")
    with caplog.at_level(logging.DEBUG, logger=target_logger.name):
        # Optionally force the target logger level if needed, though caplog should handle it
        # original_level = target_logger.level
        # target_logger.setLevel(logging.DEBUG)
        result = registry.metric("success_metric")(pl.DataFrame())
        # target_logger.setLevel(original_level) # Restore level

        assert result == 10
        # Check if the specific message is present in the captured records
        assert any(
            "'success_metric' Succeeded." in record.getMessage()
            for record in caplog.records
            if record.name == target_logger.name and record.levelno == logging.DEBUG
        ), f"Log message not found in captured records: {caplog.text}"


def test_wrapper_failure(caplog):
    @registry.register
    def fail_metric(_df):
        raise ValueError("Broke")

    with pytest.raises(MetricError, match="Metric 'fail_metric' failed: Broke"):
        registry.metric("fail_metric")(pl.DataFrame())
    assert "'fail_metric' FAILED: Broke" in caplog.text
    assert "ValueError: Broke" in caplog.text
