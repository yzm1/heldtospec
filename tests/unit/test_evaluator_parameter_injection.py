import polars as pl
import pytest

from heldtospec import registry
from heldtospec.config import AnalysisTask
from heldtospec.evaluator import _evaluate_iterative_column_metrics, _metrics_for_col


@pytest.fixture(autouse=True)
def clear_registry_fixture():
    """Isolate the registry, then put back exactly what was there.

    This used to clear on the way in *and* on the way out without restoring.
    Because `discover_and_load_all_metrics()` skips modules already present in
    `sys.modules` - assuming their `@register` side effects still stand - an
    emptied registry can never be repopulated. Every test that ran after this
    file therefore saw zero metrics, and those that needed a real one either
    failed or, worse, passed vacuously.
    """
    saved = registry._REGISTRY.copy()
    registry._REGISTRY.clear()
    yield
    registry._REGISTRY.clear()
    registry._REGISTRY.update(saved)


def test_metrics_for_col_parses_default_metrics():
    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        scope="column_global",
        default_metrics=[
            "simple_metric",
            {"name": "param_metric", "parameters": {"x": 7}},
        ],
    )

    result = _metrics_for_col("col1", [], task.default_metrics)
    assert result == [("simple_metric", {}), ("param_metric", {"x": 7})]


def test_evaluate_iterative_column_metrics_passes_parameters():
    @registry.register(
        parameters={"x": {"type": int, "required": True, "description": "Echo value"}}
    )
    def echo_param(_df: pl.LazyFrame, x: int) -> int:
        return x

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        scope="column_global",
        default_metrics=[{"name": "echo_param", "parameters": {"x": 42}}],
    )

    df = pl.LazyFrame({"col1": [1, 2, 3]})
    results = _evaluate_iterative_column_metrics(df, task, {"slice_id": 1})

    assert len(results) == 1
    assert results[0]["metric"] == "echo_param"
    assert results[0]["column"] == "col1"
    assert results[0]["value"] == 42


def test_a_parameter_the_metric_cannot_accept_is_reported_not_dropped():
    """This test used to be called `test_parameter_fallback_when_metric_rejects_kwargs`
    and asserted the value came back as 123 anyway - that a configured
    parameter could be silently discarded and the metric run without it. That
    fallback is what allowed a mistyped parameter name to yield a number
    computed from defaults rather than from what was configured.
    """

    @registry.register
    def no_kwargs_metric(_df: pl.LazyFrame) -> int:
        return 123

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        scope="column_global",
        default_metrics=[{"name": "no_kwargs_metric", "parameters": {"unused": True}}],
    )

    df = pl.LazyFrame({"col1": [1]})
    results = _evaluate_iterative_column_metrics(df, task, {})

    assert len(results) == 1
    assert results[0]["metric"] == "no_kwargs_metric"
    assert "unused" in str(results[0]["value"])


def test_a_metric_with_no_parameters_configured_still_runs():
    @registry.register
    def bare_metric(_df: pl.LazyFrame) -> int:
        return 123

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        scope="column_global",
        default_metrics=["bare_metric"],
    )

    results = _evaluate_iterative_column_metrics(pl.LazyFrame({"col1": [1]}), task, {})
    assert results[0]["value"] == 123


def test_mixed_metrics_simple_and_parameterized():
    @registry.register
    def count_rows(df: pl.LazyFrame) -> int:
        return df.select(pl.len()).collect().item()

    @registry.register(
        parameters={
            "multiplier": {
                "type": int,
                "required": True,
                "description": "Multiplier",
            }
        }
    )
    def multiply_count(df: pl.LazyFrame, multiplier: int) -> int:
        count = df.select(pl.len()).collect().item()
        return count * multiplier

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        scope="column_global",
        default_metrics=[
            "count_rows",
            {"name": "multiply_count", "parameters": {"multiplier": 10}},
        ],
    )

    df = pl.LazyFrame({"col1": [1, 2, 3]})
    results = _evaluate_iterative_column_metrics(df, task, {})

    assert [r["metric"] for r in results] == ["count_rows", "multiply_count"]
    assert [r["value"] for r in results] == [3, 30]
