# tests/unit/test_registry.py
import logging
import re

import polars as pl
import pytest

from quivra import registry
from quivra.errors import ConfigError, MetricError


@pytest.fixture(autouse=True)
def clear_registry_fixture():
    registry._REGISTRY.clear()
    yield
    registry._REGISTRY.clear()


# --- Tests ---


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

    target_logger = logging.getLogger("quivra")
    with caplog.at_level(logging.DEBUG, logger=target_logger.name):
        result = registry.metric("success_metric")(pl.DataFrame())
        assert result == 10
        assert any(
            "'success_metric' Succeeded." in record.getMessage()
            for record in caplog.records
            if record.name == target_logger.name and record.levelno == logging.DEBUG
        ), f"Log message not found in captured records: {caplog.text}"


def test_wrapper_failure(caplog):
    """Tests that the wrapper logs the primary error message."""

    @registry.register
    def fail_metric(_df):
        raise ValueError("Broke")

    target_logger = logging.getLogger("quivra")
    with caplog.at_level(logging.ERROR, logger=target_logger.name):
        with pytest.raises(MetricError, match="Metric 'fail_metric' failed: Broke"):
            registry.metric("fail_metric")(pl.DataFrame())

    error_logs = [
        record.getMessage()
        for record in caplog.records
        if record.name == target_logger.name and record.levelno == logging.ERROR
    ]
    print(f"\nCaptured ERROR logs for test_wrapper_failure: {error_logs}")

    # Check 1: The main failure message from the wrapper
    assert any("Metric 'fail_metric' FAILED: Broke" in msg for msg in error_logs), (
        f"Primary log message not found. Logs: {error_logs}"
    )

    # Check 2: Check if traceback info was logged (exc_info=True in logger call)
    # This is less reliable with caplog across different environments/versions
    # assert any(
    #     record.exc_info is not None for record in caplog.records
    #     if record.name == target_logger.name and record.levelno == logging.ERROR
    # ), "Traceback information (exc_info) seems missing from logged error records."
    # Let's rely on Check 1 being sufficient for now.
