import polars as pl
import pytest

from heldtospec.config import AnalysisTask
from heldtospec.evaluator import run_analysis_task
from heldtospec.metric_result import MetricResult
from heldtospec.registry import clear_registry, register

# --- Custom Metrics ---


def legacy_metric(lf: pl.LazyFrame) -> int:
    """A legacy metric returning a raw integer."""
    return 42


def new_metric(lf: pl.LazyFrame) -> MetricResult:
    """A new metric returning a MetricResult."""
    return MetricResult(
        value=100, details={"extra": "info"}, metadata={"timing": "fast"}
    )


def error_metric(lf: pl.LazyFrame) -> MetricResult:
    """A new metric returning an error."""
    return MetricResult(value=None, error="Something went wrong")


# --- Fixtures ---


@pytest.fixture
def setup_registry():
    """Registers custom metrics for testing."""
    from heldtospec.registry import _REGISTRY

    saved = _REGISTRY.copy()
    clear_registry()
    register(legacy_metric)
    register(new_metric)
    register(error_metric)
    yield
    clear_registry()
    _REGISTRY.update(saved)


@pytest.fixture
def sample_data():
    return pl.DataFrame({"col1": [1, 2, 3]}).lazy()


# --- Tests ---


def test_legacy_metric_compatibility(setup_registry, sample_data):
    """Test that a metric returning a raw value is wrapped correctly."""
    task = AnalysisTask(
        name="test_legacy",
        data_source_name="test_source",
        scope="slice_aggregate",
        default_metrics=["legacy_metric"],
    )

    # Mock iterator yielding one slice
    iterator = iter([(sample_data, {"slice_id": 1})])

    results, exit_code, _ = run_analysis_task(task, sample_data, iterator)

    assert len(results) == 1
    res = results[0]
    assert res["metric"] == "legacy_metric"
    assert res["value"] == 42
    assert "details" not in res  # Legacy metrics don't have details


def test_new_metric_support(setup_registry, sample_data):
    """Test that a metric returning MetricResult is handled correctly."""
    task = AnalysisTask(
        name="test_new",
        data_source_name="test_source",
        scope="slice_aggregate",
        default_metrics=["new_metric"],
    )

    iterator = iter([(sample_data, {"slice_id": 1})])

    results, exit_code, _ = run_analysis_task(task, sample_data, iterator)

    assert len(results) == 1
    res = results[0]
    assert res["metric"] == "new_metric"
    assert res["value"] == 100
    assert res["details"] == {"extra": "info"}


def test_error_metric_handling(setup_registry, sample_data):
    """Test that a metric returning an error is handled correctly."""
    task = AnalysisTask(
        name="test_error",
        data_source_name="test_source",
        scope="slice_aggregate",
        default_metrics=["error_metric"],
    )

    iterator = iter([(sample_data, {"slice_id": 1})])

    results, exit_code, _ = run_analysis_task(task, sample_data, iterator)

    assert len(results) == 1
    res = results[0]
    assert res["metric"] == "error_metric"
    assert str(res["value"]).startswith("ERROR: Something went wrong")
    assert res["error"] == "Something went wrong"
