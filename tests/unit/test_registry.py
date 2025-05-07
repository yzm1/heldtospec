# tests/unit/test_registry.py
import polars as pl
import pytest

from quivra import registry
from quivra.errors import ConfigError
from quivra.errors import MetricError


@pytest.fixture(autouse=True)
def clear_registry_fixture():
    registry._REGISTRY.clear()


def test_register_class():
    @registry.register
    class MyMetric:
        name = "my_metric_class"

        def __call__(self, df):
            return 1

    assert "my_metric_class" in registry.get_all_metrics()
    metric_instance = registry.metric("my_metric_class")
    assert callable(metric_instance)
    # Check underlying instance type if needed (more complex due to wrapper)
    # assert isinstance(getattr(metric_instance, '__self__', None), MyMetric)


def test_register_function():
    @registry.register
    def my_func_metric(df):
        return 2

    # Name assigned automatically as 'my_func_metric' by fallback
    assert "my_func_metric" in registry.get_all_metrics()
    metric_func = registry.metric("my_func_metric")
    assert callable(metric_func)
    # assert metric_func.__wrapped__ == my_func_metric # Check wrapped function


def test_register_function_with_dot_name():
    # Test assigning .name attribute before registration
    def metric_to_register(df):
        return 3

    metric_to_register.name = "dot_name_metric"
    registry.register(metric_to_register)  # Register after assigning name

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
    def success_metric(df):
        return 10

    # Relies on fallback name 'success_metric'
    result = registry.metric("success_metric")(pl.DataFrame())
    assert result == 10
    assert "'success_metric' Succeeded" in caplog.text


def test_wrapper_failure(caplog):
    @registry.register
    def fail_metric(df):
        raise ValueError("Broke")

    # Relies on fallback name 'fail_metric'
    with pytest.raises(MetricError, match="Metric 'fail_metric' failed: Broke"):
        registry.metric("fail_metric")(pl.DataFrame())
    assert "'fail_metric' FAILED: Broke" in caplog.text
    assert "ValueError: Broke" in caplog.text
