"""Tests for Jupyter notebook HTML representations (_repr_html_ methods)."""

import polars as pl
import pytest

from quivra.api import ValidationResult
from quivra.evaluator import ThresholdViolation
from quivra.results import ExecutionStatus, RunResult, TaskResult


class TestValidationResultRepr:
    """Test ValidationResult._repr_html_ method."""

    def test_repr_html_success(self):
        """Test HTML representation for successful validation."""
        results_df = pl.DataFrame({
            "metric": ["row_count", "column_null_percentage"],
            "value": [1000.0, 0.05],
            "status": ["passed", "passed"]
        })
        
        result = ValidationResult(
            passed=True,
            results=results_df,
            violations=[],
            exit_code=0
        )
        
        html = result._repr_html_()
        
        # Check basic structure
        assert '<div' in html
        assert 'Quivra Validation Result' in html
        assert 'PASSED' in html
        assert '2 metrics evaluated' in html
        assert 'Exit Code' in html
        
        # Should not show violations section
        assert 'View Violations' not in html

    def test_repr_html_with_violations(self):
        """Test HTML representation with violations."""
        results_df = pl.DataFrame({
            "metric": ["row_count", "column_null_percentage"],
            "value": [500.0, 0.25],
            "status": ["failed", "failed"]
        })
        
        violations = [
            {"metric": "row_count", "column": None, "value": 500, "threshold_type": "min", "threshold": 1000},
            {"metric": "column_null_percentage", "column": "age", "value": 0.25, "threshold_type": "max", "threshold": 0.1}
        ]
        
        result = ValidationResult(
            passed=False,
            results=results_df,
            violations=violations,
            exit_code=3
        )
        
        html = result._repr_html_()
        
        # Check violation display
        assert 'FAILED' in html
        assert '<strong style="color: #dc3545;">Violations:</strong> 2' in html
        assert 'View Violations' in html
        assert 'row_count' in html
        assert 'column_null_percentage' in html
        assert 'min 1000' in html
        assert 'max 0.1' in html

    def test_repr_html_results_preview(self):
        """Test that results preview is included."""
        results_df = pl.DataFrame({
            "metric": ["metric_1", "metric_2", "metric_3"],
            "value": [100, 200, 300],
        })
        
        result = ValidationResult(
            passed=True,
            results=results_df,
            exit_code=0
        )
        
        html = result._repr_html_()
        
        # Should include results preview
        assert 'View Results Preview' in html
        assert 'first 5 rows' in html


class TestTaskResultRepr:
    """Test TaskResult._repr_html_ method."""

    def test_repr_html_success(self):
        """Test HTML representation for successful task."""
        task = TaskResult(
            task_name="data_quality_checks",
            status=ExecutionStatus.SUCCESS,
            records=[{"metric": "row_count", "value": 1000}],
            violations=[],
            duration_seconds=2.5
        )
        
        html = task._repr_html_()
        
        assert 'Task: data_quality_checks' in html
        assert 'SUCCESS' in html
        assert '<strong>Records:</strong> 1' in html
        assert '<strong>Violations:</strong> 0' in html
        assert '2.50s' in html

    def test_repr_html_with_violations(self):
        """Test HTML representation for task with violations."""
        violations = [
            ThresholdViolation(
                metric="null_count",
                column="age",
                value=50,
                threshold_type="max",
                threshold=10
            )
        ]
        
        task = TaskResult(
            task_name="null_checks",
            status=ExecutionStatus.FAILURE,
            records=[],
            violations=violations,
            duration_seconds=1.2
        )
        
        html = task._repr_html_()
        
        assert 'FAILURE' in html
        assert 'View Violations' in html
        assert 'null_count' in html
        assert 'age' in html

    def test_repr_html_with_error(self):
        """Test HTML representation for task with error."""
        task = TaskResult(
            task_name="broken_task",
            status=ExecutionStatus.ERROR,
            records=[],
            violations=[],
            error="Connection timeout",
            duration_seconds=0.1
        )
        
        html = task._repr_html_()
        
        assert 'ERROR' in html
        assert 'Connection timeout' in html


class TestRunResultRepr:
    """Test RunResult._repr_html_ method."""

    def test_repr_html_success(self):
        """Test HTML representation for successful pipeline run."""
        task1 = TaskResult(
            task_name="task_1",
            status=ExecutionStatus.SUCCESS,
            records=[{"metric": "m1", "value": 100}],
            violations=[],
            duration_seconds=1.0
        )
        
        task2 = TaskResult(
            task_name="task_2",
            status=ExecutionStatus.SUCCESS,
            records=[{"metric": "m2", "value": 200}],
            violations=[],
            duration_seconds=1.5
        )
        
        run = RunResult(
            status=ExecutionStatus.SUCCESS,
            tasks=[task1, task2],
            start_time=0.0,
            end_time=2.5
        )
        
        html = run._repr_html_()
        
        assert 'Pipeline Run' in html
        assert 'SUCCESS' in html
        assert '<strong>Tasks:</strong> 2' in html
        assert '<strong>Metrics:</strong> 2' in html
        assert '<strong>Violations:</strong> 0' in html
        assert '2.50s' in html
        assert 'Task Results' in html
        assert 'task_1' in html
        assert 'task_2' in html

    def test_repr_html_with_failures(self):
        """Test HTML representation for failed pipeline run."""
        violations = [
            ThresholdViolation(
                metric="check1",
                column="col1",
                value=50,
                threshold_type="max",
                threshold=10
            )
        ]
        
        task1 = TaskResult(
            task_name="failing_task",
            status=ExecutionStatus.FAILURE,
            records=[],
            violations=violations,
            duration_seconds=1.0
        )
        
        run = RunResult(
            status=ExecutionStatus.FAILURE,
            tasks=[task1],
            start_time=0.0,
            end_time=1.0
        )
        
        html = run._repr_html_()
        
        assert 'FAILURE' in html
        assert '<strong>Violations:</strong> 1' in html
        assert 'failing_task' in html

    def test_repr_html_with_global_errors(self):
        """Test HTML representation with global errors."""
        run = RunResult(
            status=ExecutionStatus.ERROR,
            tasks=[],
            global_errors=["Config file not found", "Invalid schema"],
            start_time=0.0,
            end_time=0.1
        )
        
        html = run._repr_html_()
        
        assert 'ERROR' in html
        assert 'Global Errors (2)' in html
        assert 'Config file not found' in html
        assert 'Invalid schema' in html

    def test_repr_html_partial_success(self):
        """Test HTML representation for partial success."""
        task1 = TaskResult(
            task_name="success_task",
            status=ExecutionStatus.SUCCESS,
            records=[{"metric": "m1", "value": 100}],
            violations=[],
            duration_seconds=1.0
        )
        
        task2 = TaskResult(
            task_name="failed_task",
            status=ExecutionStatus.FAILURE,
            records=[],
            violations=[ThresholdViolation("m2", None, 0, "min", 10)],
            duration_seconds=0.5
        )
        
        run = RunResult(
            status=ExecutionStatus.PARTIAL,
            tasks=[task1, task2],
            start_time=0.0,
            end_time=1.5
        )
        
        html = run._repr_html_()
        
        assert 'PARTIAL' in html
        assert '<strong>Tasks:</strong> 2' in html
        assert 'success_task' in html
        assert 'failed_task' in html
