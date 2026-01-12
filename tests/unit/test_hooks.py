from unittest.mock import MagicMock, patch

import pytest

from quivra.config import AnalysisTask, DataSourceDefinition, RootConfig
from quivra.hooks.base import PipelineHook
from quivra.pipeline_executor import PipelineExecutor
from quivra.results import ExecutionStatus


class MockHook(PipelineHook):
    def __init__(self):
        self.call_counts = {
            "on_pipeline_start": 0,
            "on_data_source_loaded": 0,
            "on_task_start": 0,
            "on_task_success": 0,
            "on_task_error": 0,
            "on_pipeline_end": 0,
        }
        self.last_config = None
        self.last_run_result = None

    def on_pipeline_start(self, config):
        self.call_counts["on_pipeline_start"] += 1
        self.last_config = config

    def on_data_source_loaded(self, name, lf, duration):
        self.call_counts["on_data_source_loaded"] += 1

    def on_task_start(self, task):
        self.call_counts["on_task_start"] += 1

    def on_task_success(self, task, result):
        self.call_counts["on_task_success"] += 1

    def on_task_error(self, task, error):
        self.call_counts["on_task_error"] += 1

    def on_pipeline_end(self, result):
        self.call_counts["on_pipeline_end"] += 1
        self.last_run_result = result


@pytest.fixture
def clean_executor():
    return PipelineExecutor()


@patch("quivra.pipeline_executor.build_dataset")
@patch("quivra.pipeline_executor.run_analysis_task")
def test_hooks_lifecycle(mock_run_task, mock_build_ds, clean_executor):
    # Setup mocks
    mock_build_ds.return_value = MagicMock()
    mock_run_task.return_value = ([{"metric": "m1", "value": 1}], 0, [])

    # Configure executor with our hook
    hook = MockHook()
    clean_executor.hook_manager.hooks.append(hook)

    # Create Config with fully mocked attributes
    cfg = MagicMock(spec=RootConfig)

    ds = MagicMock(spec=DataSourceDefinition)
    ds.name = "source1"

    task1 = MagicMock(spec=AnalysisTask)
    task1.name = "task1"
    task1.data_source_name = "source1"
    task1.scope = "each_column"
    task1.scope_options = {}

    task2 = MagicMock(spec=AnalysisTask)
    task2.name = "task2"
    task2.data_source_name = "source1"
    task2.scope = "each_column"
    task2.scope_options = {}

    cfg.data_sources = [ds]
    cfg.analysis_tasks = [task1, task2]

    deg = MagicMock()
    deg.continue_on_error = True
    deg.max_failures = 10
    deg.max_failure_percentage = None
    deg.model_copy.return_value = deg
    cfg.degradation = deg

    # Execute
    result = clean_executor.execute(cfg)

    # Assertions
    assert hook.call_counts["on_pipeline_start"] == 1
    assert hook.last_config == cfg

    assert hook.call_counts["on_data_source_loaded"] == 1

    assert hook.call_counts["on_task_start"] == 2
    assert hook.call_counts["on_task_success"] == 2
    assert hook.call_counts["on_task_error"] == 0

    assert hook.call_counts["on_pipeline_end"] == 1
    assert hook.last_run_result == result


@patch("quivra.pipeline_executor.build_dataset")
@patch("quivra.pipeline_executor.run_analysis_task")
def test_hooks_on_error(mock_run_task, mock_build_ds, clean_executor):
    mock_build_ds.return_value = MagicMock()

    # Mock failure for task1
    def side_effect(task, *args, **kwargs):
        if task.name == "task1":
            raise ValueError("Task Failed")
        return ([{"metric": "m1", "value": 1}], 0, [])

    mock_run_task.side_effect = side_effect

    hook = MockHook()
    clean_executor.hook_manager.hooks.append(hook)

    cfg = MagicMock(spec=RootConfig)
    ds = MagicMock(spec=DataSourceDefinition)
    ds.name = "source1"
    task1 = MagicMock(spec=AnalysisTask)
    task1.name = "task1"
    task1.data_source_name = "source1"
    task1.scope = "each_column"
    task1.scope_options = {}

    cfg.data_sources = [ds]
    cfg.analysis_tasks = [task1]

    deg = MagicMock()
    deg.continue_on_error = True
    deg.max_failures = 10
    deg.max_failure_percentage = None
    deg.model_copy.return_value = deg
    cfg.degradation = deg

    result = clean_executor.execute(cfg)

    assert hook.call_counts["on_task_start"] == 1
    assert hook.call_counts["on_task_error"] == 1
    assert hook.call_counts["on_task_success"] == 0
    assert hook.call_counts["on_pipeline_end"] == 1
