"""Helper utilities for plugin testing."""

from typing import Any, Callable
from unittest.mock import Mock

import polars as pl

from quivra.ingest.base import DataSourceDefinition, DataSourcePlugin
from quivra.output.base import OutputTarget
from quivra.registry import _REGISTRY as METRICS_REGISTRY


def register_test_metric(
    name: str,
    func: Callable[[pl.LazyFrame], Any],
    cleanup: bool = True,
) -> None:
    """
    Register a test metric in the global registry.
    
    Parameters
    ----------
    name : str
        Metric name.
    func : Callable
        Metric function.
    cleanup : bool, default=True
        Whether to automatically clean up on test completion.
        
    Notes
    -----
    If cleanup=True, use with pytest's request.addfinalizer to ensure cleanup.
    
    Examples
    --------
    >>> def my_test_metric(df: pl.LazyFrame) -> MetricResult:
    ...     return MetricResult(value=42.0)
    >>> 
    >>> register_test_metric("test_metric", my_test_metric)
    >>> # Use metric in tests...
    >>> unregister_test_metric("test_metric")
    """
    from quivra.registry import MetricMetadata
    
    METRICS_REGISTRY[name] = MetricMetadata(
        callable=func,
        name=name,
        description=f"Test metric: {name}",
    )


def unregister_test_metric(name: str) -> None:
    """
    Unregister a test metric from the global registry.
    
    Parameters
    ----------
    name : str
        Metric name to remove.
    """
    if name in METRICS_REGISTRY:
        del METRICS_REGISTRY[name]


def mock_data_source(
    name: str = "test_source",
    data: pl.DataFrame | pl.LazyFrame | None = None,
) -> DataSourcePlugin:
    """
    Create a mock data source plugin for testing.
    
    Parameters
    ----------
    name : str, default="test_source"
        Source identifier.
    data : pl.DataFrame | pl.LazyFrame | None
        Data to return. If None, returns empty DataFrame.
        
    Returns
    -------
    DataSourcePlugin
        Mock data source plugin.
        
    Examples
    --------
    >>> test_df = pl.DataFrame({"id": [1, 2, 3]})
    >>> source = mock_data_source("my_source", test_df)
    >>> 
    >>> # Use in tests
    >>> can_handle = source.can_handle(DataSourceDefinition(type="my_source"))
    >>> df = source.load(DataSourceDefinition(type="my_source"))
    """
    if data is None:
        data = pl.DataFrame({"id": []})
    
    if isinstance(data, pl.DataFrame):
        data = data.lazy()
    
    class MockSource(DataSourcePlugin):
        def can_handle(self, source: DataSourceDefinition) -> bool:
            return source.type == name
        
        def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
            return data
    
    return MockSource()


def mock_output_target(
    name: str = "test_output",
    write_callback: Callable[[Any, dict], None] | None = None,
) -> OutputTarget:
    """
    Create a mock output target for testing.
    
    Parameters
    ----------
    name : str, default="test_output"
        Output type identifier.
    write_callback : Callable | None
        Optional callback to invoke on write. Receives (result, config).
        
    Returns
    -------
    OutputTarget
        Mock output target.
        
    Examples
    --------
    >>> results = []
    >>> def capture_results(result, config):
    ...     results.append(result)
    >>> 
    >>> output = mock_output_target("capture", write_callback=capture_results)
    >>> output.write({"passed": True}, {"verbosity": "detailed"})
    >>> assert len(results) == 1
    """
    class MockOutput(OutputTarget):
        def write(self, result: Any, config: dict[str, Any]) -> None:
            if write_callback:
                write_callback(result, config)
    
    return MockOutput()


class TestMetricBuilder:
    """
    Builder for creating test metrics with predictable behavior.
    
    Examples
    --------
    >>> builder = TestMetricBuilder("test_metric")
    >>> builder.returns_value(100.0).with_details({"count": 5})
    >>> metric = builder.build()
    >>> 
    >>> result = metric(df)
    >>> assert result.value == 100.0
    >>> assert result.details["count"] == 5
    """
    
    def __init__(self, name: str):
        self.name = name
        self._value: Any = None
        self._error: str | None = None
        self._details: dict[str, Any] = {}
    
    def returns_value(self, value: Any) -> "TestMetricBuilder":
        """Set the metric return value."""
        self._value = value
        return self
    
    def with_error(self, error: str) -> "TestMetricBuilder":
        """Set an error message."""
        self._error = error
        self._value = None
        return self
    
    def with_details(self, details: dict[str, Any]) -> "TestMetricBuilder":
        """Set metric details."""
        self._details = details
        return self
    
    def build(self) -> Callable:
        """Build the test metric function."""
        from quivra.metric_result import MetricResult
        
        def test_metric(df: pl.LazyFrame, **kwargs) -> MetricResult:
            return MetricResult(
                value=self._value,
                details=self._details,
                error=self._error,
            )
        
        return test_metric
    
    def register(self) -> None:
        """Build and register the metric."""
        register_test_metric(self.name, self.build())
