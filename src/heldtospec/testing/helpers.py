"""Helper utilities for plugin testing."""

from typing import Any, Callable

import polars as pl

from heldtospec.ingest.base import DataSourceDefinition, DataSourcePlugin
from heldtospec.output.base import OutputTarget
from heldtospec.registry import _REGISTRY as METRICS_REGISTRY
from heldtospec.registry import MetricMetadata

#: Names this module put into the registry, and what each one displaced.
#:
#: `unregister_test_metric` had no way to tell a test metric from a built-in,
#: so `unregister_test_metric("row_count")` -- a plausible typo -- deleted a
#: real metric for the rest of the process, and every run afterwards reported
#: "Metric 'row_count' not found". A helper whose name promises it only
#: touches test metrics has to be able to tell which those are.
_REGISTERED_HERE: dict[str, "MetricMetadata | None"] = {}


def register_test_metric(
    name: str,
    func: Callable[[pl.LazyFrame], Any],
    cleanup: bool = True,
) -> Callable[[], None]:
    """
    Register a test metric in the global registry.

    Parameters
    ----------
    name : str
        Metric name.
    func : Callable
        Metric function.
    cleanup : bool, default=True
        Whether the returned undo callable *restores* whatever was registered
        under `name` before, rather than merely removing the test metric. This
        matters when a test deliberately shadows a built-in metric.

    Returns
    -------
    Callable[[], None]
        Call it to undo the registration. Pass it to
        `request.addfinalizer(...)`, or call it in a fixture teardown.

    Notes
    -----
    Registration is global and immediate. Nothing schedules its removal - this
    function has no access to the test's lifecycle - so the caller must run the
    returned callable (or `unregister_test_metric`).

    `cleanup` used to be documented as "whether to automatically clean up on
    test completion" and was read by nothing: `ast` showed the name never
    appeared in the body, and ruff could not flag it because `ARG001` is in this
    project's ignore list. A test metric therefore outlived its test, and
    registering a name that already existed replaced a built-in for the rest of
    the session with no warning:

        register_test_metric("row_count", ...) replaced the builtin silently: True

    Examples
    --------
    >>> import polars as pl
    >>> from heldtospec.metric_result import MetricResult
    >>> def my_test_metric(df: pl.LazyFrame) -> MetricResult:
    ...     return MetricResult(value=42.0)
    >>> from heldtospec.registry import get_all_metrics
    >>> undo = register_test_metric("doctest_metric", my_test_metric)
    >>> "doctest_metric" in get_all_metrics()
    True

    The returned callable removes it again, so a test can register a metric
    without leaking it into the ones that follow:

    >>> undo()
    >>> "doctest_metric" in get_all_metrics()
    False
    """
    from heldtospec.log import logger

    previous = METRICS_REGISTRY.get(name)
    if previous is not None:
        logger.warning(
            "register_test_metric('%s') replaces a metric that is already "
            "registered. Call the returned callable to put it back.",
            name,
        )

    METRICS_REGISTRY[name] = MetricMetadata(
        callable=func,
        name=name,
        description=f"Test metric: {name}",
    )
    _REGISTERED_HERE[name] = previous

    def undo() -> None:
        _REGISTERED_HERE.pop(name, None)
        if cleanup and previous is not None:
            METRICS_REGISTRY[name] = previous
        else:
            METRICS_REGISTRY.pop(name, None)

    return undo


def unregister_test_metric(name: str) -> None:
    """
    Unregister a metric that `register_test_metric` put in the registry.

    Restores whatever the registration displaced, so unregistering a name
    that shadowed a built-in leaves the built-in rather than a hole.

    Parameters
    ----------
    name : str
        Metric name to remove. It must be one this module registered.

    Raises
    ------
    ValueError
        If `name` was not registered through `register_test_metric`. This
        used to delete it anyway, so `unregister_test_metric("row_count")`
        -- a plausible typo -- removed a built-in for the rest of the
        process and every later run reported that metric as not found. An
        immediate error beats a silent one that surfaces somewhere else.
    """
    if name not in _REGISTERED_HERE:
        raise ValueError(
            f"'{name}' was not registered through register_test_metric, so "
            "this would delete a metric it did not create. Registered here: "
            f"{sorted(_REGISTERED_HERE)}"
        )

    previous = _REGISTERED_HERE.pop(name)
    if previous is not None:
        METRICS_REGISTRY[name] = previous
    else:
        METRICS_REGISTRY.pop(name, None)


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

    Notes
    -----
    `name` is matched against the source's ``alias``. It used to be matched
    against ``source.type``, which no source has - `DataSourceDefinition` is
    `FileSource | DatabaseSource`, and neither model declares a `type` field -
    so `can_handle` returned False for every possible input and the mock could
    never claim a source. The example was not runnable either:
    `DataSourceDefinition` is a union alias, so `DataSourceDefinition(type=...)`
    raises `TypeError: 'types.UnionType' object is not callable`.

    Examples
    --------
    >>> from heldtospec.config.models import FileSource
    >>> test_df = pl.DataFrame({"id": [1, 2, 3]})
    >>> source = mock_data_source("my_source", test_df)
    >>>
    >>> definition = FileSource(alias="my_source", path="unused.csv")
    >>> assert source.can_handle(definition)
    >>> df = source.load(definition)
    """
    if data is None:
        lazy_data = pl.DataFrame({"id": []}).lazy()
    elif isinstance(data, pl.DataFrame):
        lazy_data = data.lazy()
    else:
        lazy_data = data

    class MockSource(DataSourcePlugin):
        def can_handle(self, source: DataSourceDefinition) -> bool:
            return getattr(source, "alias", None) == name

        def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
            return lazy_data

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
        # `name` was accepted and never referenced. Recording it makes the
        # parameter mean something and lets a test assert which mock it holds.
        output_name = name

        def write(self, result: Any, config: dict[str, Any]) -> None:
            if write_callback:
                write_callback(result, config)

    return MockOutput()


class TestMetricBuilder:
    """
    Builder for creating test metrics with predictable behavior.

    Examples
    --------
    >>> import polars as pl
    >>> builder = TestMetricBuilder("test_metric")
    >>> _ = builder.returns_value(100.0).with_details({"count": 5})
    >>> metric = builder.build()
    >>> result = metric(pl.LazyFrame({"id": [1, 2, 3]}))
    >>> result.value
    100.0
    >>> result.details["count"]
    5
    """

    # This is a public test helper, not a pytest test container.  Without the
    # marker, importing it into a test module produces a collection warning
    # because the class name starts with ``Test`` and defines ``__init__``.
    __test__ = False

    def __init__(self, name: str):
        self.name = name
        self._value: Any = None
        self._error: str | None = None
        self._details: dict[str, Any] = {}

    def returns_value(self, value: Any) -> "TestMetricBuilder":
        """Set the metric return value, clearing any error.

        The mirror of `with_error`, which clears the value. Without it the
        two setters were asymmetric and the builder was order-dependent:
        `.with_error("boom").returns_value(5)` produced a result carrying
        both a value and an error, which is a `MetricResult` no metric can
        return, while the reverse order produced only the error.
        """
        self._value = value
        self._error = None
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
        from heldtospec.metric_result import MetricResult

        def test_metric(df: pl.LazyFrame, **kwargs: Any) -> MetricResult:
            return MetricResult(
                value=self._value,
                details=self._details,
                error=self._error,
            )

        return test_metric

    def register(self) -> Callable[[], None]:
        """Build and register the metric, returning the undo callable.

        This discarded what `register_test_metric` hands back, so a metric
        registered through the builder could not be removed again: it stayed
        in the global registry for the rest of the process, and the caller
        had no handle to undo it. Pass the return value to
        `request.addfinalizer(...)` or call it in a fixture teardown.
        """
        return register_test_metric(self.name, self.build())
