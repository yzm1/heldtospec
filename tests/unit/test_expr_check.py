import polars as pl
import pytest

from quivra.config import AnalysisTask, ParameterizedMetric
from quivra.metrics.validity_checks import expr_check


def test_expr_check_boolean_pass():
    df = pl.LazyFrame({"a": [1, 2, 3]})
    # All > 0
    result = expr_check(df, "a > 0", mode="boolean")
    assert result.value == 100.0
    assert result.details["passed"] == 3
    assert result.details["total"] == 3


def test_expr_check_boolean_fail():
    df = pl.LazyFrame({"a": [1, -1, 3]})
    # 2/3 > 0
    result = expr_check(df, "a > 0", mode="boolean")
    assert result.value == pytest.approx(66.666, 0.01)
    assert result.details["passed"] == 2
    assert result.details["total"] == 3


def test_expr_check_scalar():
    df = pl.LazyFrame({"a": [1, 2, 3]})
    # Mean = 2.0
    result = expr_check(df, "AVG(a)", mode="scalar")
    assert result.value == 2.0


def test_expr_check_auto_boolean():
    df = pl.LazyFrame({"a": [1, 2, 3]})
    result = expr_check(df, "a > 0")  # Should infer boolean
    assert result.value == 100.0


def test_expr_check_auto_scalar():
    df = pl.LazyFrame({"a": [1, 2, 3]})
    result = expr_check(df, "MAX(a)")  # Should infer scalar
    assert result.value == 3.0


def test_expr_check_invalid_expr():
    df = pl.LazyFrame({"a": [1, 2, 3]})
    result = expr_check(df, "invalid syntax")
    assert result.value is None
    assert result.error is not None


def test_config_shorthand():
    task = AnalysisTask.model_validate(
        {"name": "test", "dataset": "ds", "scope": "table", "expr": "a > 0"}
    )

    assert len(task.default_metrics) == 1
    metric = task.default_metrics[0]
    assert isinstance(metric, ParameterizedMetric)
    assert metric.name == "expr_check"
    assert metric.parameters["expression"] == "a > 0"
