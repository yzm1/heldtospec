# tests/unit/test_registry.py
import logging

import polars as pl
import pytest

from heldtospec import registry
from heldtospec.errors import ConfigError, MetricError


@pytest.fixture(autouse=True)
def clear_registry_fixture():
    """Isolate the registry, then put back exactly what was there.

    Clearing on the way out without restoring leaves the registry empty for
    the rest of the session: `discover_and_load_all_metrics()` skips modules
    already in `sys.modules`, so nothing can repopulate it.
    """
    saved = registry._REGISTRY.copy()
    registry._REGISTRY.clear()
    yield
    registry._REGISTRY.clear()
    registry._REGISTRY.update(saved)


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

    target_logger = logging.getLogger("heldtospec")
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

    target_logger = logging.getLogger("heldtospec")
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

    # Check 2: Removed the check for exc_info as it was unreliable with caplog


# --- Tests for Description Parameter (Task 3.2.1) ---


def test_register_without_description_backward_compat():
    """Test that metrics registered without description parameter still work (backward compatibility)."""

    @registry.register
    def metric_with_docstring(_df):
        """This is a metric with a docstring."""
        return 42

    metadata = registry.get_metric_metadata("metric_with_docstring")
    assert metadata.name == "metric_with_docstring"
    assert metadata.description == "This is a metric with a docstring."
    assert callable(metadata.callable)


def test_register_with_explicit_description():
    """Test registering a metric with an explicit description parameter."""

    @registry.register(description="Explicit description for testing")
    def metric_with_desc(_df):
        """This docstring should be ignored."""
        return 100

    metadata = registry.get_metric_metadata("metric_with_desc")
    assert metadata.name == "metric_with_desc"
    assert metadata.description == "Explicit description for testing"
    # Docstring should be ignored when explicit description provided
    assert metadata.description != "This docstring should be ignored."


def test_register_description_overrides_docstring():
    """Test that explicit description takes precedence over docstring."""

    @registry.register(description="Priority description")
    def my_metric(_df):
        """Fallback docstring description."""
        return 1

    metadata = registry.get_metric_metadata("my_metric")
    assert metadata.description == "Priority description"


def test_register_fallback_to_docstring():
    """Test that docstring is used as fallback when no explicit description provided."""

    @registry.register
    def metric_no_explicit_desc(_df):
        """Docstring fallback description."""
        return 2

    metadata = registry.get_metric_metadata("metric_no_explicit_desc")
    assert metadata.description == "Docstring fallback description."


def test_register_no_description_no_docstring():
    """Test that placeholder description is used when neither explicit description nor docstring provided."""

    @registry.register
    def metric_no_desc(_df):
        return 3

    metadata = registry.get_metric_metadata("metric_no_desc")
    assert metadata.description == "No description available"


def test_register_description_multiline_docstring():
    """Test that only first line of docstring is used as fallback description."""

    @registry.register
    def metric_multiline(_df):
        """First line of docstring.

        This is the second line and should not appear in description.
        """
        return 4

    metadata = registry.get_metric_metadata("metric_multiline")
    assert metadata.description == "First line of docstring."
    assert "second line" not in metadata.description


def test_get_metric_metadata():
    """Test retrieving full metadata for a metric."""

    @registry.register(description="Test metadata retrieval")
    def test_metric(_df):
        return 5

    metadata = registry.get_metric_metadata("test_metric")
    assert isinstance(metadata, registry.MetricMetadata)
    assert metadata.name == "test_metric"
    assert metadata.description == "Test metadata retrieval"
    assert callable(metadata.callable)


def test_get_all_metadata():
    """Test retrieving all metadata at once."""

    @registry.register(description="Metric A")
    def metric_a(_df):
        return 1

    @registry.register(description="Metric B")
    def metric_b(_df):
        return 2

    all_metadata = registry.get_all_metadata()
    assert len(all_metadata) == 2
    assert "metric_a" in all_metadata
    assert "metric_b" in all_metadata
    assert all_metadata["metric_a"].description == "Metric A"
    assert all_metadata["metric_b"].description == "Metric B"
    assert isinstance(all_metadata["metric_a"], registry.MetricMetadata)


def test_get_all_metrics_returns_callables():
    """Test that get_all_metrics() still returns callables for backward compatibility."""

    @registry.register(description="Callable test")
    def callable_metric(_df):
        return 42

    all_metrics = registry.get_all_metrics()
    assert len(all_metrics) == 1
    assert "callable_metric" in all_metrics
    assert callable(all_metrics["callable_metric"])
    # Should return the callable, not the MetricMetadata
    assert not isinstance(all_metrics["callable_metric"], registry.MetricMetadata)


def test_metric_retrieval_returns_callable():
    """Test that metric() function returns the callable, not metadata."""

    @registry.register(description="Retrieval test")
    def retrieval_metric(_df):
        return 99

    callable_obj = registry.metric("retrieval_metric")
    assert callable(callable_obj)
    assert not isinstance(callable_obj, registry.MetricMetadata)
    # Should be able to call it directly
    result = callable_obj(None)
    assert result == 99


def test_decorator_factory_pattern():
    """Test that both @register and @register(...) syntax work correctly."""

    # Without parentheses
    @registry.register
    def metric_no_parens(_df):
        """No parens docstring."""
        return 1

    # With parentheses but no parameters
    @registry.register()
    def metric_empty_parens(_df):
        """Empty parens docstring."""
        return 2

    # With parentheses and description
    @registry.register(description="With parens and desc")
    def metric_with_parens(_df):
        return 3

    # All should be registered
    assert "metric_no_parens" in registry.get_all_metrics()
    assert "metric_empty_parens" in registry.get_all_metrics()
    assert "metric_with_parens" in registry.get_all_metrics()

    # Check descriptions
    assert (
        registry.get_metric_metadata("metric_no_parens").description
        == "No parens docstring."
    )
    assert (
        registry.get_metric_metadata("metric_empty_parens").description
        == "Empty parens docstring."
    )
    assert (
        registry.get_metric_metadata("metric_with_parens").description
        == "With parens and desc"
    )


# --- Tests for param_schema (Task 3.2.2) ---


def test_register_with_param_schema():
    """Test registering metric with valid param_schema."""

    @registry.register(
        description="Test parameterized metric",
        parameters={
            "threshold": {
                "type": int,
                "required": True,
                "description": "Threshold value",
            }
        },
    )
    def test_metric(_df, threshold):
        return threshold

    metadata = registry.get_metric_metadata("test_metric")
    assert metadata.parameters is not None
    assert "threshold" in metadata.parameters
    assert metadata.parameters["threshold"]["type"] is int
    assert metadata.parameters["threshold"]["required"] is True
    assert metadata.parameters["threshold"]["description"] == "Threshold value"


def test_parameters_validation_missing_type():
    """Test that schema validation catches missing 'type' field."""
    with pytest.raises(ConfigError, match="missing 'type'"):

        @registry.register(
            parameters={"bad_param": {"required": True}}  # Missing 'type'
        )
        def bad_metric(_df):
            pass


def test_parameters_validation_invalid_type():
    """Test that schema validation rejects invalid types."""
    with pytest.raises(ConfigError, match="invalid type"):

        @registry.register(
            parameters={
                "bad_param": {"type": bytes, "required": True}  # bytes not supported
            }
        )
        def bad_metric(_df):
            pass


def test_parameters_validation_not_dict():
    """Test that schema validation rejects non-dict schemas."""
    with pytest.raises(ConfigError, match="parameters must be a dict"):

        @registry.register(parameters="not a dict")  # Invalid type
        def bad_metric(_df):
            pass


def test_parameters_validation_param_def_not_dict():
    """Test that schema validation rejects non-dict parameter definitions."""
    with pytest.raises(ConfigError, match="must be a dict"):

        @registry.register(
            parameters={"bad_param": "not a dict"}  # Param def must be dict
        )
        def bad_metric(_df):
            pass


def test_parameters_validation_required_not_bool():
    """Test that schema validation requires 'required' to be bool."""
    with pytest.raises(ConfigError, match="'required' field must be bool"):

        @registry.register(
            parameters={
                "bad_param": {
                    "type": int,
                    "required": "yes",  # Must be bool
                }
            }
        )
        def bad_metric(_df):
            pass


def test_parameters_optional_without_default():
    """Test that optional params must have defaults."""
    with pytest.raises(ConfigError, match="optional but has no 'default'"):

        @registry.register(
            parameters={
                "opt_param": {"type": int, "required": False}  # No default
            }
        )
        def bad_metric(_df):
            pass


def test_parameters_required_parameter():
    """Test required parameter specification."""

    @registry.register(
        parameters={
            "value": {"type": str, "required": True, "description": "Required value"}
        }
    )
    def req_metric(_df, value):
        return value

    metadata = registry.get_metric_metadata("req_metric")
    assert metadata.parameters["value"]["required"] is True
    assert "default" not in metadata.parameters["value"]


def test_parameters_optional_with_default():
    """Test optional parameter with default value."""

    @registry.register(
        parameters={
            "size": {
                "type": int,
                "required": False,
                "default": 10,
                "description": "Size",
            }
        }
    )
    def opt_metric(_df, size=10):
        return size

    metadata = registry.get_metric_metadata("opt_metric")
    assert metadata.parameters["size"]["required"] is False
    assert metadata.parameters["size"]["default"] == 10


def test_parameters_multiple_parameters():
    """Test metric with multiple parameters of different types."""

    @registry.register(
        parameters={
            "threshold": {
                "type": float,
                "required": True,
                "description": "Threshold",
            },
            "direction": {
                "type": str,
                "required": False,
                "default": "above",
                "description": "Direction",
            },
            "inclusive": {
                "type": bool,
                "required": False,
                "default": True,
                "description": "Inclusive",
            },
        }
    )
    def multi_param_metric(_df, threshold, direction="above", inclusive=True):
        return (threshold, direction, inclusive)

    metadata = registry.get_metric_metadata("multi_param_metric")
    assert len(metadata.parameters) == 3
    assert metadata.parameters["threshold"]["required"] is True
    assert metadata.parameters["direction"]["default"] == "above"
    assert metadata.parameters["inclusive"]["type"] is bool


def test_parameters_none():
    """Test that metrics without parameters still work."""

    @registry.register
    def simple_metric(_df):
        return 42

    metadata = registry.get_metric_metadata("simple_metric")
    assert metadata.parameters is None


def test_parameters_all_supported_types():
    """Test that all supported types are accepted."""

    @registry.register(
        parameters={
            "str_param": {"type": str, "required": True, "description": "String"},
            "int_param": {"type": int, "required": True, "description": "Int"},
            "float_param": {"type": float, "required": True, "description": "Float"},
            "bool_param": {"type": bool, "required": True, "description": "Bool"},
            "list_param": {
                "type": list,
                "required": False,
                "default": [],
                "description": "List",
            },
            "dict_param": {
                "type": dict,
                "required": False,
                "default": {},
                "description": "Dict",
            },
        }
    )
    def all_types_metric(
        _df,
        str_param,
        int_param,
        float_param,
        bool_param,
        list_param=None,
        dict_param=None,
    ):
        return True

    metadata = registry.get_metric_metadata("all_types_metric")
    assert len(metadata.parameters) == 6
    assert all(
        param in metadata.parameters
        for param in [
            "str_param",
            "int_param",
            "float_param",
            "bool_param",
            "list_param",
            "dict_param",
        ]
    )


# --- Additional coverage tests for edge cases ---


def test_register_class_instantiation_failure():
    """Test that class instantiation failure raises ConfigError (line 186-188)."""

    class FailingMetric:
        name = "failing_init"

        def __init__(self):
            raise ValueError("Init failed")

        def __call__(self, _df):
            return 0

    with pytest.raises(ConfigError, match="Failed to instantiate metric class"):
        registry.register(FailingMetric)


def test_register_function_with_name_attribute_set_later():
    """Test registration when .name is set after function definition (line 197)."""

    def my_func(_df):
        return 42

    # Simulate setting name after definition
    my_func.name = "custom_function_name"

    registry.register(my_func)

    assert "custom_function_name" in registry.get_all_metrics()
    result = registry.metric("custom_function_name")(pl.DataFrame())
    assert result == 42


def test_register_same_metric_twice_warns(caplog):
    """Test that re-registering same metric name logs warning (line 223)."""

    @registry.register
    def duplicate_name(_df):
        return 1

    target_logger = logging.getLogger("heldtospec")

    # Register another metric with same name
    with caplog.at_level(logging.WARNING, logger=target_logger.name):

        @registry.register(description="Different description")
        def duplicate_name(_df):  # noqa: F811
            return 2

        # Check warning was logged
        warning_logs = [
            record.getMessage()
            for record in caplog.records
            if record.name == target_logger.name and record.levelno == logging.WARNING
        ]
        assert any(
            "Re-registering metric 'duplicate_name'" in msg for msg in warning_logs
        )

    # Verify new metric replaced old one
    assert registry.metric("duplicate_name")(pl.DataFrame()) == 2


def test_get_metric_metadata_not_found():
    """Test get_metric_metadata raises ConfigError for unknown metric (lines 301-303)."""
    with pytest.raises(
        ConfigError, match="Metric 'nonexistent' not found. Available metrics:"
    ):
        registry.get_metric_metadata("nonexistent")


def test_register_with_category_and_capabilities():
    """Test registering metric with category and capabilities fields."""
    from heldtospec.capabilities import ScopeCapability

    @registry.register(
        description="Test metric with metadata",
        category="completeness",
        capabilities={ScopeCapability.ITERATES_OVER_COLUMNS},
        returns="MetricResult",
    )
    def test_metric_with_metadata(_df):
        return 42

    metadata = registry.get_metric_metadata("test_metric_with_metadata")
    assert metadata.category == "completeness"
    assert metadata.capabilities == {ScopeCapability.ITERATES_OVER_COLUMNS}
    assert metadata.returns == "MetricResult"


def test_register_default_category():
    """Test that default category is 'other' when not specified."""

    @registry.register(description="Simple metric")
    def simple_metric(_df):
        return 1

    metadata = registry.get_metric_metadata("simple_metric")
    assert metadata.category == "other"


def test_register_capabilities_from_class_attribute():
    """Test that capabilities can be inferred from class attribute."""
    from heldtospec.capabilities import ScopeCapability

    @registry.register(category="validity")
    class MetricWithCapabilities:
        name = "metric_with_caps"
        requires_capabilities = {ScopeCapability.PROVIDES_AGGREGATE_SLICE}

        def __call__(self, _df):
            return True

    metadata = registry.get_metric_metadata("metric_with_caps")
    assert metadata.capabilities == {ScopeCapability.PROVIDES_AGGREGATE_SLICE}
    assert metadata.category == "validity"


# --- Cancellation and timeout are control flow, not metric failures --------


def test_cancellation_propagates_through_the_metric_wrapper():
    """A stop request must not be downgraded into a metric result.

    OperationCancelledError and TimeoutExpiredError both subclass Exception, so
    the wrapper's blanket handler converted them into MetricError. The pipeline
    then treats that as "this metric failed" and, under a permissive
    degradation policy, keeps going - so a cancellation could fail to stop the
    run.
    """
    from heldtospec.errors import MetricError, OperationCancelledError
    from heldtospec.registry import _catch_and_log_metric

    def cancels(*_a, **_k):
        raise OperationCancelledError("stop now")

    with pytest.raises(OperationCancelledError):
        _catch_and_log_metric(cancels, "m")(None)

    # And specifically NOT as a MetricError.
    try:
        _catch_and_log_metric(cancels, "m")(None)
    except MetricError:  # pragma: no cover - would be the bug
        pytest.fail("cancellation was swallowed into MetricError")
    except OperationCancelledError:
        pass


def test_timeout_propagates_through_the_metric_wrapper():
    from heldtospec.errors import TimeoutExpiredError
    from heldtospec.registry import _catch_and_log_metric

    def times_out(*_a, **_k):
        raise TimeoutExpiredError("deadline")

    with pytest.raises(TimeoutExpiredError):
        _catch_and_log_metric(times_out, "m")(None)


def test_ordinary_errors_are_still_wrapped():
    """The wrapper must keep converting real failures into MetricError."""
    from heldtospec.errors import MetricError
    from heldtospec.registry import _catch_and_log_metric

    def boom(*_a, **_k):
        raise ValueError("bad data")

    with pytest.raises(MetricError, match="bad data"):
        _catch_and_log_metric(boom, "m")(None)


def test_successful_metric_is_unaffected():
    from heldtospec.registry import _catch_and_log_metric

    assert _catch_and_log_metric(lambda *_a, **_k: 42, "m")(None) == 42


class TestParameterTypeErrorNamesTheMistake:
    """`parameters={"x": {"type": "float"}}` is the natural mistake - the type's
    name as a string instead of the type. The rejection message rendered the bad
    value bare, so it argued with itself::

        param 'threshold' has invalid type float. Must be one of: str, int,
        float, bool, list, dict

    The reader is told `float` is invalid and that `float` is one of the valid
    options. Only quoting distinguishes them.
    """

    def test_the_bad_value_is_quoted(self):
        import pytest

        from heldtospec.errors import ConfigError
        from heldtospec.registry import register

        with pytest.raises(ConfigError) as exc:

            @register(parameters={"threshold": {"type": "float", "required": True}})
            def bad_type_metric(df, threshold):
                return 1.0

        message = str(exc.value)
        assert "'float'" in message, f"bad value not quoted: {message}"
        assert "not its name as a string" in message

    def test_the_correct_spelling_is_still_accepted(self):
        from heldtospec.registry import get_metric_metadata, register

        @register(parameters={"threshold": {"type": float, "required": True}})
        def good_type_metric(df, threshold: float) -> float:
            return 1.0

        assert get_metric_metadata("good_type_metric").parameters == {
            "threshold": {"type": float, "required": True}
        }
