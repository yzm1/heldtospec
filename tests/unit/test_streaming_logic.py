import pytest
from unittest.mock import MagicMock, patch
import polars as pl
from quivra.config import AnalysisTask
from quivra.evaluator import _evaluate_slice_aggregate, _evaluate_iterative_column_metrics
from quivra.execution.runner import execute_metric
from quivra.metric_result import MetricResult

def test_streaming_injection_slice_aggregate():
    """Test that streaming=True is injected into params for slice aggregate metrics."""
    df = pl.LazyFrame({"col1": [1, 2, 3]})
    task = AnalysisTask(
        name="test", 
        dataset="ds", 
        scope="table",
        default_metrics=["row_count"]
    )
    meta = {}
    
    # Mock execute_metric and get_metric_funcs
    with patch("quivra.evaluator.execute_metric") as mock_exec, \
         patch("quivra.evaluator.get_metric_funcs") as mock_get_funcs:
        
        mock_exec.return_value = (MetricResult(value=3), 1.0)
        mock_get_funcs.return_value = [lambda x: x]
        
        _evaluate_slice_aggregate(df, task, meta, streaming=True)
        
        # Check calls
        assert mock_exec.called
        args, kwargs = mock_exec.call_args
        # kwargs['parameters'] should contain streaming=True
        params = args[3] # 4th arg is params
        assert params.get("streaming") is True

def test_streaming_injection_iterative_column():
    """Test that streaming=True is injected into params for column metrics."""
    df = pl.LazyFrame({"col1": [1, 2, 3]})
    task = AnalysisTask(
        name="test", 
        dataset="ds", 
        scope="each_column",
        default_metrics=["basic_stats"]
    )
    meta = {}
    
    with patch("quivra.evaluator.execute_metric") as mock_exec, \
         patch("quivra.evaluator.get_metric_funcs") as mock_get_funcs:
        
        mock_exec.return_value = (MetricResult(value=3), 1.0)
        mock_get_funcs.return_value = [lambda x: x]
        
        _evaluate_iterative_column_metrics(df, task, meta, streaming=True)
        
        assert mock_exec.called
        # Check one of the calls
        args, kwargs = mock_exec.call_args
        params = args[3]
        assert params.get("streaming") is True

def test_runner_safely_strips_streaming():
    """Test that execute_metric safely strips 'streaming' if metric doesn't support it."""
    
    # Define a metric that DOES NOT accept streaming or kwargs
    def strict_metric(data):
        return 1
    
    # Define a metric that DOES accept streaming
    def streaming_metric(data, streaming=False):
        return 2 if streaming else 1
    
    # Define a metric that accepts kwargs
    def kwargs_metric(data, **kwargs):
        return kwargs.get("streaming", False)

    df = pl.LazyFrame({"a": [1]})
    
    # 1. Strict metric - should not crash, streaming stripped
    res, _ = execute_metric(
        "strict", strict_metric, df, 
        parameters={"streaming": True}, 
        task_name="t"
    )
    assert res.value == 1 # Ran successfully
    
    # 2. Streaming aware metric
    res, _ = execute_metric(
        "streaming", streaming_metric, df,
        parameters={"streaming": True},
        task_name="t"
    )
    assert res.value == 2 # Received True
    
    # 3. Kwargs metric
    res, _ = execute_metric(
        "kwargs", kwargs_metric, df,
        parameters={"streaming": True},
        task_name="t"
    )
    assert res.value is True # Received True via kwargs
