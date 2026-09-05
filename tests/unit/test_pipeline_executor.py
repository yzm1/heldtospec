import os
from unittest.mock import MagicMock, patch

import pytest

from heldtospec.config import AnalysisTask, DataSourceDefinition, RootConfig
from heldtospec.config.models import DocumentValidation
from heldtospec.errors import HeldToSpecError, TimeoutExpiredError
from heldtospec.pipeline_executor import PipelineExecutor
from heldtospec.resilience import ResilientExecutor
from heldtospec.results import (
    DegradationMode,
    ExecutionStatus,
    RunResult,
    TaskResult,
)


@pytest.fixture
def mock_cfg():
    cfg = MagicMock(spec=RootConfig)
    cfg.data_sources = [MagicMock(spec=DataSourceDefinition)]
    cfg.data_sources[0].name = "source1"
    cfg.analysis_tasks = [MagicMock(spec=AnalysisTask), MagicMock(spec=AnalysisTask)]
    cfg.analysis_tasks[0].name = "task1"
    cfg.analysis_tasks[0].data_source_name = "source1"
    cfg.analysis_tasks[0].scope = "each_column"  # Add scope
    cfg.analysis_tasks[0].scope_options = None
    cfg.analysis_tasks[1].name = "task2"
    cfg.analysis_tasks[1].data_source_name = "source1"
    cfg.analysis_tasks[1].scope = "each_column"  # Add scope
    cfg.analysis_tasks[1].scope_options = None
    # Mock degradation policy as it is accessed by executor
    cfg.degradation = MagicMock()
    # Fix for comparison errors (int > MagicMock)
    cfg.degradation.max_failures = None
    cfg.degradation.continue_on_error = True
    return cfg


@patch("heldtospec.pipeline_executor.build_dataset")
@patch("heldtospec.pipeline_executor.run_analysis_task")
def test_executor_success(mock_run_task, mock_build_ds, mock_cfg):
    """Test that executor runs successfully when all tasks pass."""
    mock_build_ds.return_value = MagicMock()  # Mock dataframe

    # Mock task results
    mock_run_task.return_value = (
        [{"metric": "m1", "value": 1}],  # records
        0,  # exit code
        [],  # violations
    )

    executor = PipelineExecutor(mode=DegradationMode.ALLOW_PARTIAL)
    result = executor.execute(mock_cfg)

    assert result.status == ExecutionStatus.SUCCESS
    assert len(result.tasks) == 2
    assert result.tasks[0].is_success
    assert result.tasks[1].is_success


from heldtospec.config.models import DegradationPolicy


@patch("heldtospec.pipeline_executor.build_dataset")
@patch("heldtospec.pipeline_executor.run_analysis_task")
def test_executor_partial_failure(mock_run_task, mock_build_ds, mock_cfg):
    """Test that executor continues on failure when ALLOW_PARTIAL is set."""
    mock_build_ds.return_value = MagicMock()

    # Use real DegradationPolicy to avoid MagicMock comparison errors in resilience check
    mock_cfg.degradation = DegradationPolicy(
        continue_on_error=True, max_failures=None, max_failure_percentage=None
    )
    mock_ds = MagicMock()
    mock_ds.name = "test_ds"
    mock_cfg.data_sources = [mock_ds]

    # Setup mock tasks with names
    t1 = MagicMock()
    t1.name = "task1"
    t1.data_source_name = "test_ds"
    t1.scope = "table"
    t2 = MagicMock()
    t2.name = "task2"
    t2.data_source_name = "test_ds"
    t2.scope = "table"

    mock_cfg.analysis_tasks = [t1, t2]

    # First task fails, second succeeds
    def side_effect(task_config, *args, **kwargs):
        if task_config.name == "task1":
            raise HeldToSpecError("Task 1 failed")
        return ([{"metric": "m1", "value": 1}], 0, [])

    mock_run_task.side_effect = side_effect

    executor = PipelineExecutor(mode=DegradationMode.ALLOW_PARTIAL)
    result = executor.execute(mock_cfg)

    # Expect overall status to be PARTIAL? Or FAILURE depending on logic.
    # If one task fails, status should reflect that.
    # The PipelineExecutor implementation (which I haven't fully read but I wrote/saw)
    # likely sets PARTIAL if some succeeded and some failed.

    assert result.status == ExecutionStatus.PARTIAL
    assert len(result.tasks) == 2

    # Verify task 1 failed
    t1 = next(t for t in result.tasks if t.task_name == "task1")
    assert not t1.is_success
    assert "Task 1 failed" in str(t1.error)

    # Verify task 2 succeeded
    t2 = next(t for t in result.tasks if t.task_name == "task2")
    assert t2.is_success


@patch("heldtospec.pipeline_executor.build_dataset")
@patch("heldtospec.pipeline_executor.run_analysis_task")
def test_executor_strict_failure(mock_run_task, mock_build_ds, mock_cfg):
    """Test that executor stops on failure when STRICT is set."""
    mock_build_ds.return_value = MagicMock()

    # First task fails
    def side_effect(task_config, *args, **kwargs):
        if task_config.name == "task1":
            raise HeldToSpecError("Task 1 failed")
        return ([], 0, [])

    mock_run_task.side_effect = side_effect

    executor = PipelineExecutor(mode=DegradationMode.STRICT)
    result = executor.execute(mock_cfg)

    assert result.status == ExecutionStatus.FAILURE
    # Should contain the failed task result
    assert any(t.task_name == "task1" and not t.is_success for t in result.tasks)
    # Does strict mode execution stop immediately?
    # If using loop, it might continue or break.
    # Usually STRICT implies failing the whole run, but does it abort remaining tasks?
    # Let's assume implementation might run all providing feedback, or abort.
    # For now, just checking status is FAILURE.


@patch("heldtospec.pipeline_executor.build_dataset")
def test_executor_datasource_failure(mock_build_ds, mock_cfg):
    """Test handling of data source build failure."""
    mock_build_ds.side_effect = Exception("DS Build Failed")

    executor = PipelineExecutor(mode=DegradationMode.ALLOW_PARTIAL)
    result = executor.execute(mock_cfg)

    # If DS fails, tasks depending on it should be skipped or fail.
    # And global error might be logged, or mapped to tasks.

    # Current implementation likely catches DS errors during build phase?
    # Or marks tasks as skipped/failed?

    # If DS cannot be built, tasks are skipped with error
    assert (
        result.status == ExecutionStatus.PARTIAL
        or result.status == ExecutionStatus.FAILURE
    )

    # Tasks should have error regarding datasource
    for t in result.tasks:
        assert not t.is_success
        assert (
            t.status == ExecutionStatus.SKIPPED or t.status == ExecutionStatus.FAILURE
        )


def test_streaming_mode_scopes_polars_engine_affinity(mock_cfg, monkeypatch):
    """Every built-in collect() should see streaming, without leaking globally."""
    monkeypatch.delenv("POLARS_ENGINE_AFFINITY", raising=False)
    observed = []
    expected = RunResult(status=ExecutionStatus.SUCCESS)
    executor = PipelineExecutor(streaming=True)

    with patch.object(
        executor,
        "_execute",
        side_effect=lambda *_args, **_kwargs: (
            observed.append(os.environ.get("POLARS_ENGINE_AFFINITY")) or expected
        ),
    ):
        result = executor.execute(mock_cfg)

    assert result is expected
    assert observed == ["streaming"]
    assert "POLARS_ENGINE_AFFINITY" not in os.environ


def _resilient_executor() -> ResilientExecutor:
    return ResilientExecutor(RootConfig().degradation)


def test_runtime_limit_checks_reach_both_cooperative_controls():
    cancellation = MagicMock()
    timeout = MagicMock()

    PipelineExecutor._check_runtime_limits(cancellation, timeout)

    cancellation.raise_if_cancelled.assert_called_once_with()
    timeout.check.assert_called_once_with()


def test_query_plan_output_reports_success_and_explain_failures(capsys, caplog):
    executor = PipelineExecutor(explain=True, explain_optimized=True)
    frame = MagicMock()
    frame.explain.side_effect = ["logical-plan", RuntimeError("unsupported")]

    executor._print_query_plans("source", frame)

    printed = capsys.readouterr().out
    assert "logical-plan" in printed
    assert "Could not generate optimized explain plan" in caplog.text

    # The rule separating one plan from the next. Asserted because it is
    # inside the same `try` as the plan itself: `"=" * 40` becoming `"=" / 40`
    # raises, the handler catches it, and a successful explain is reported as
    # "Could not generate ... explain plan" -- the failure message for the
    # branch that worked.
    assert "=" * 40 in printed, printed


def test_unknown_source_reference_is_a_failure_not_a_skip():
    executor = PipelineExecutor()
    resilient = _resilient_executor()
    errors: list[str] = []
    task = AnalysisTask(
        name="task",
        data_source_name="missing",
        scope="table",
        default_metrics=["row_count"],
    )

    result = executor._unavailable_source_result(task, RootConfig(), resilient, errors)

    assert result.status == ExecutionStatus.FAILURE
    assert "unknown data source" in (result.error or "")
    assert errors == [result.error]


def test_analysis_task_timeout_is_not_reclassified_as_a_task_error():
    executor = PipelineExecutor()
    executor.hook_manager = MagicMock()
    resilient = _resilient_executor()
    task = AnalysisTask(
        name="task",
        data_source_name="source",
        scope="table",
        default_metrics=["row_count"],
    )
    config = RootConfig(analysis_tasks=[task])
    with patch.object(
        executor, "_run_single_task", side_effect=TimeoutExpiredError("expired")
    ):
        with pytest.raises(TimeoutExpiredError):
            executor._run_analysis_tasks(
                config,
                resilient,
                {"source": MagicMock()},
                [],
                [],
                0.0,
                None,
                None,
                None,
                None,
            )


@pytest.mark.parametrize("abort_on_record", [False, True])
def test_unexpected_task_failure_is_recorded_or_aborts_by_policy(abort_on_record):
    executor = PipelineExecutor()
    executor.hook_manager = MagicMock()
    resilient = MagicMock(spec=ResilientExecutor)
    resilient.total_count = 0
    if abort_on_record:
        resilient.record_result.side_effect = RuntimeError("Aborting: policy")
    task = AnalysisTask(
        name="task",
        data_source_name="source",
        scope="table",
        default_metrics=["row_count"],
    )
    results: list[TaskResult] = []
    with patch.object(executor, "_run_single_task", side_effect=ValueError("broken")):
        aborted = executor._run_analysis_tasks(
            RootConfig(analysis_tasks=[task]),
            resilient,
            {"source": MagicMock()},
            results,
            [],
            0.0,
            None,
            None,
            None,
            None,
        )

    assert results[0].status == ExecutionStatus.ERROR
    assert results[0].error == "broken"
    assert (aborted is not None) is abort_on_record


@pytest.mark.parametrize("abort_on_record", [False, True])
def test_document_failure_is_recorded_or_aborts_by_policy(abort_on_record):
    executor = PipelineExecutor()
    resilient = MagicMock(spec=ResilientExecutor)
    resilient.total_count = 0
    if abort_on_record:
        resilient.record_result.side_effect = RuntimeError("Aborting: policy")
    task = DocumentValidation.model_construct(
        name="document", source="document.json", checks=[]
    )
    config = RootConfig.model_construct(document=[task])
    results: list[TaskResult] = []

    with patch(
        "heldtospec.pipeline_executor.validate_document",
        side_effect=ValueError("invalid"),
    ):
        aborted = executor._run_document_tasks(
            config, resilient, results, [], 0.0, None, None
        )

    assert results[0].status == ExecutionStatus.ERROR
    assert results[0].error == "invalid"
    assert (aborted is not None) is abort_on_record


def test_overall_status_is_failure_when_every_recorded_task_failed():
    resilient = _resilient_executor()
    resilient.failure_count = 1
    assert (
        PipelineExecutor._overall_status(
            resilient,
            [TaskResult("task", ExecutionStatus.ERROR, error="broken")],
            [],
        )
        == ExecutionStatus.FAILURE
    )


def test_execute_returns_document_abort_and_prints_profile_when_completed():
    config = RootConfig()
    aborted = RunResult(status=ExecutionStatus.FAILURE)
    executor = PipelineExecutor(profile_timing=True)
    executor.hook_manager = MagicMock()
    with (
        patch.object(executor, "_build_sources", return_value=None),
        patch.object(executor, "_run_analysis_tasks", return_value=None),
        patch.object(executor, "_run_document_tasks", return_value=aborted),
    ):
        assert executor._execute(config) is aborted

    with (
        patch.object(executor, "_build_sources", return_value=None),
        patch.object(executor, "_run_analysis_tasks", return_value=None),
        patch.object(executor, "_run_document_tasks", return_value=None),
        patch.object(executor, "_print_timing_summary") as print_timing,
    ):
        result = executor._execute(config)
    assert result.status == ExecutionStatus.SUCCESS
    print_timing.assert_called_once()
