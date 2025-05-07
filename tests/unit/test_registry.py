# tests/unit/test_registry.py
import logging

import polars as pl
import pytest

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
    with caplog.at_level(logging.DEBUG, logger="quivra.registry"):
        logging.getLogger("quivra.registry").setLevel(logging.DEBUG)
        result = registry.metric("success_metric")(pl.DataFrame())
        assert result == 10
        assert "'success_metric' Succeeded" in caplog.text


def test_wrapper_failure(caplog):
    @registry.register
    def fail_metric(_df):
        raise ValueError("Broke")

    with pytest.raises(MetricError, match="Metric 'fail_metric' failed: Broke"):
        registry.metric("fail_metric")(pl.DataFrame())
    assert "'fail_metric' FAILED: Broke" in caplog.text
    assert "ValueError: Broke" in caplog.text
