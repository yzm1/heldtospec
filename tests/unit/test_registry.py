# tests/unit/test_registry.py
import logging  # Import logging

import polars as pl
import pytest

# Assuming src layout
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
            return 1  # Use _df for unused param

    assert "my_metric_class" in registry.get_all_metrics()
    metric_instance = registry.metric("my_metric_class")
    assert callable(metric_instance)


def test_register_function():
    @registry.register
    def my_func_metric(_df):
        return 2  # Use _df for unused param

    assert "my_func_metric" in registry.get_all_metrics()
    metric_func = registry.metric("my_func_metric")
    assert callable(metric_func)


def test_register_function_with_dot_name():
    def metric_to_register(_df):
        return 3  # Use _df for unused param

    metric_to_register.name = "dot_name_metric"
    registry.register(metric_to_register)
    assert "dot_name_metric" in registry.get_all_metrics()
    metric_func = registry.metric("dot_name_metric")
    assert callable(metric_func)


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
        return 10  # Use _df for unused param

    # FIXED: Set log level to DEBUG for this test to capture the success message
    with caplog.at_level(logging.DEBUG, logger="quivra.registry"):
        result = registry.metric("success_metric")(pl.DataFrame())
        assert result == 10
        # Check for the DEBUG level success message
        assert "'success_metric' Succeeded" in caplog.text


def test_wrapper_failure(caplog):
    @registry.register
    def fail_metric(_df):
        raise ValueError("Broke")  # Use _df for unused param

    with pytest.raises(MetricError, match="Metric 'fail_metric' failed: Broke"):
        registry.metric("fail_metric")(pl.DataFrame())
    # Check for the ERROR level failure message
    assert "'fail_metric' FAILED: Broke" in caplog.text
    assert "ValueError: Broke" in caplog.text  # Original exception is also logged
