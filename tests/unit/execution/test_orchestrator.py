"""Tests for the PipelineOrchestrator."""

from unittest.mock import Mock, patch

import polars as pl
import pytest

from quivra.config import AnalysisTask, RootConfig
from quivra.errors import ConfigError, ExitCode
from quivra.execution.orchestrator import PipelineOrchestrator
from quivra.results import ExecutionStatus, RunResult


@pytest.fixture
def mock_pipeline_executor():
    with patch("quivra.execution.orchestrator.PipelineExecutor") as mock:
        yield mock


@pytest.fixture
def mock_get_scope():
    with patch("quivra.execution.orchestrator.get_scope") as mock:
        yield mock


@pytest.fixture
def mock_validate_caps():
    with patch("quivra.execution.orchestrator.validate_metric_capabilities") as mock:
        yield mock


@pytest.fixture
def basic_config():
    task = AnalysisTask(name="task1", dataset="ds1", scope="table")
    return RootConfig(analysis_tasks=[task])


class TestPipelineOrchestrator:
    def test_init(self, basic_config):
        orch = PipelineOrchestrator(basic_config)
        assert orch.cfg == basic_config
        assert orch.validate_only is False

    def test_run_success(
        self, basic_config, mock_pipeline_executor, mock_get_scope, mock_validate_caps
    ):
        # Setup mocks
        mock_scope_cls = Mock()
        mock_get_scope.return_value = mock_scope_cls

        executor_instance = mock_pipeline_executor.return_value
        result_mock = Mock(spec=RunResult)
        result_mock.status = ExecutionStatus.SUCCESS
        result_mock.tasks = []
        result_mock.global_errors = []
        executor_instance.execute.return_value = result_mock

        orch = PipelineOrchestrator(basic_config)
        df, exit_code, violations = orch.run()

        # Check execution
        assert exit_code == ExitCode.SUCCESS
        executor_instance.execute.assert_called_once()
        mock_validate_caps.assert_called_once()
        assert isinstance(df, pl.DataFrame)

    def test_run_validation_failure_filtering(
        self, mock_pipeline_executor, mock_get_scope, mock_validate_caps
    ):
        task1 = AnalysisTask(name="task1", dataset="ds1", scope="table")
        task2 = AnalysisTask(name="task2", dataset="ds1", scope="table")

        config = RootConfig(analysis_tasks=[task1, task2])

        # Setup scope mocks
        mock_get_scope.return_value = Mock()

        # Make validate_caps raise ConfigError for task1
        def side_effect(task, caps):
            if task.name == "task1":
                raise ConfigError("Task1 invalid")
            return None

        mock_validate_caps.side_effect = side_effect

        orch = PipelineOrchestrator(config)

        # Mock executor result
        executor_instance = mock_pipeline_executor.return_value
        result_mock = Mock(spec=RunResult)
        result_mock.status = ExecutionStatus.SUCCESS
        result_mock.tasks = []
        result_mock.global_errors = []

        # Capture state during execution
        def execute_side_effect(cfg, **kwargs):
            tasks = cfg.analysis_tasks
            # Verify filtering happened
            assert len(tasks) == 1
            assert tasks[0].name == "task2"
            return result_mock

        executor_instance.execute.side_effect = execute_side_effect

        orch.run()

        # Verify config was restored
        assert len(config.analysis_tasks) == 2

    def test_validate_only_raises(
        self, basic_config, mock_get_scope, mock_validate_caps
    ):
        mock_get_scope.return_value = Mock()
        mock_validate_caps.side_effect = ConfigError("Fail")

        orch = PipelineOrchestrator(basic_config, validate_only=True)

        with pytest.raises(ConfigError):
            orch.run()

    def test_process_results_failure(
        self, basic_config, mock_pipeline_executor, mock_get_scope, mock_validate_caps
    ):
        mock_get_scope.return_value = Mock()
        executor_instance = mock_pipeline_executor.return_value

        result_mock = Mock(spec=RunResult)
        result_mock.status = ExecutionStatus.FAILURE
        result_mock.tasks = []
        result_mock.global_errors = []
        executor_instance.execute.return_value = result_mock

        orch = PipelineOrchestrator(basic_config)
        _, exit_code, _ = orch.run()

        assert exit_code == ExitCode.METRIC_ERROR
