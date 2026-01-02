import polars as pl
import pytest

from quivra import registry
from quivra.config import AnalysisTask
from quivra.evaluator import _evaluate_iterative_column_metrics, _metrics_for_col


@pytest.fixture(autouse=True)
def clear_registry_fixture():
    registry._REGISTRY.clear()
    yield
    registry._REGISTRY.clear()


def test_metrics_for_col_parses_default_metrics():
    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        data_view_strategy="column_global",
        default_metrics=[
            "simple_metric",
            {"name": "param_metric", "parameters": {"x": 7}},
        ],
    )

    result = _metrics_for_col("col1", [], task.default_metrics)
    assert result == [("simple_metric", {}), ("param_metric", {"x": 7})]


def test_evaluate_iterative_column_metrics_passes_parameters():
    @registry.register(
        param_schema={"x": {"type": int, "required": True, "description": "Echo value"}}
    )
    def echo_param(_df: pl.LazyFrame, x: int) -> int:
        return x

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        data_view_strategy="column_global",
        default_metrics=[{"name": "echo_param", "parameters": {"x": 42}}],
    )

    df = pl.LazyFrame({"col1": [1, 2, 3]})
    results = _evaluate_iterative_column_metrics(df, task, {"slice_id": 1})

    assert len(results) == 1
    assert results[0]["metric"] == "echo_param"
    assert results[0]["column"] == "col1"
    assert results[0]["value"] == 42


def test_parameter_fallback_when_metric_rejects_kwargs():
    @registry.register
    def no_kwargs_metric(_df: pl.LazyFrame) -> int:
        return 123

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        data_view_strategy="column_global",
        default_metrics=[{"name": "no_kwargs_metric", "parameters": {"unused": True}}],
    )

    df = pl.LazyFrame({"col1": [1]})
    results = _evaluate_iterative_column_metrics(df, task, {})

    assert len(results) == 1
    assert results[0]["metric"] == "no_kwargs_metric"
    assert results[0]["value"] == 123


def test_mixed_metrics_simple_and_parameterized():
    @registry.register
    def count_rows(df: pl.LazyFrame) -> int:
        return df.select(pl.len()).collect().item()

    @registry.register(
        param_schema={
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
        data_view_strategy="column_global",
        default_metrics=[
            "count_rows",
            {"name": "multiply_count", "parameters": {"multiplier": 10}},
        ],
    )

    df = pl.LazyFrame({"col1": [1, 2, 3]})
    results = _evaluate_iterative_column_metrics(df, task, {})

    assert [r["metric"] for r in results] == ["count_rows", "multiply_count"]
    assert [r["value"] for r in results] == [3, 30]
