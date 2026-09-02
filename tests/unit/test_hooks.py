from unittest.mock import MagicMock, patch

import pytest

from heldtospec.actions import ResultAction
from heldtospec.api import ValidationResult
from heldtospec.cli.runner import run_pipeline
from heldtospec.config import AnalysisTask, DataSourceDefinition, RootConfig
from heldtospec.hooks.base import PipelineHook
from heldtospec.hooks.manager import HookManager
from heldtospec.pipeline_executor import PipelineExecutor
from heldtospec.results import ExecutionStatus, RunResult, TaskResult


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


@patch("heldtospec.pipeline_executor.build_dataset")
@patch("heldtospec.pipeline_executor.run_analysis_task")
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
    assert isinstance(hook.last_run_result, ValidationResult)
    assert hook.last_run_result.task_outcomes[0]["name"] == result.tasks[0].task_name


@patch("heldtospec.pipeline_executor.build_dataset")
@patch("heldtospec.pipeline_executor.run_analysis_task")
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

    clean_executor.execute(cfg)

    assert hook.call_counts["on_task_start"] == 1
    assert hook.call_counts["on_task_error"] == 1
    assert hook.call_counts["on_task_success"] == 0
    assert hook.call_counts["on_pipeline_end"] == 1


# --- a hook saw a start it might never see an end for -------------------------
#
# `on_pipeline_start` fired at the top of the run and `on_pipeline_end` at the
# bottom, with no `finally` between them. HookManager catches `Exception` per
# hook - correctly, since swallowing KeyboardInterrupt would make Ctrl-C
# useless - so a BaseException propagated out and the end event never arrived:
#
#     no failure                     -> ['start', 'task_start', 'end']
#     hook raises KeyboardInterrupt  -> ['start', 'task_start']
#
# heldtospec treats cancellation as a first-class path (cancellation.py,
# cli/signals.py), so this is how a long run is expected to end.


class _Recording(PipelineHook):
    def __init__(self, raise_on_task_start=None):
        self.calls = []
        self._boom = raise_on_task_start

    def on_pipeline_start(self, config):
        self.calls.append("start")

    def on_task_start(self, task):
        self.calls.append("task_start")
        if self._boom is not None:
            raise self._boom

    def on_pipeline_end(self, result):
        self.calls.append("end")


@pytest.fixture
def runnable_config():
    return RootConfig(
        data_sources=[DataSourceDefinition(name="ds", files=[])],
        analysis_tasks=[
            AnalysisTask(
                name="t",
                dataset="ds",
                scope="each_column",
                columns={"a": ["column_null_percentage"]},
            )
        ],
    )


def _run(executor, cfg, hook):
    executor.hook_manager.register(hook)
    with (
        patch("heldtospec.pipeline_executor.build_dataset", return_value=MagicMock()),
        patch(
            "heldtospec.pipeline_executor.run_analysis_task",
            return_value=([{"metric": "m", "value": 1}], 0, []),
        ),
    ):
        try:
            return executor.execute(cfg)
        except BaseException as exc:  # noqa: BLE001 - the point of the test
            return exc


class TestEveryStartGetsAnEnd:
    @pytest.mark.parametrize(
        "boom",
        [None, ValueError("nope"), KeyboardInterrupt(), SystemExit(2)],
        ids=["clean", "exception", "keyboard-interrupt", "system-exit"],
    )
    def test_the_end_event_always_arrives(self, clean_executor, runnable_config, boom):
        hook = _Recording(boom)
        _run(clean_executor, runnable_config, hook)
        assert hook.calls[0] == "start"
        assert "end" in hook.calls, f"start fired, end did not: {hook.calls}"

    @pytest.mark.parametrize(
        "boom",
        [None, KeyboardInterrupt()],
        ids=["clean", "keyboard-interrupt"],
    )
    def test_the_end_event_arrives_exactly_once(
        self, clean_executor, runnable_config, boom
    ):
        """The guard matters: the cancellation paths fire the end themselves."""
        hook = _Recording(boom)
        _run(clean_executor, runnable_config, hook)
        assert hook.calls.count("end") == 1, hook.calls

    def test_the_original_exception_still_propagates(
        self, clean_executor, runnable_config
    ):
        """Delivering the end event must not swallow a Ctrl-C."""
        result = _run(clean_executor, runnable_config, _Recording(KeyboardInterrupt()))
        assert isinstance(result, KeyboardInterrupt)

    def test_an_ordinary_hook_exception_is_still_absorbed(
        self, clean_executor, runnable_config
    ):
        """ "Safely broadcasts" is the class's own promise; keep it."""
        result = _run(clean_executor, runnable_config, _Recording(ValueError("nope")))
        assert not isinstance(result, BaseException), (
            "a misbehaving hook took the pipeline down with it"
        )

    def test_a_reused_executor_starts_each_run_clean(
        self, clean_executor, runnable_config
    ):
        """`end_notified` is per-run state, so it has to reset on start."""
        hook = _Recording()
        clean_executor.hook_manager.register(hook)
        for _ in range(2):
            with (
                patch(
                    "heldtospec.pipeline_executor.build_dataset",
                    return_value=MagicMock(),
                ),
                patch(
                    "heldtospec.pipeline_executor.run_analysis_task",
                    return_value=([{"metric": "m", "value": 1}], 0, []),
                ),
            ):
                clean_executor.execute(runnable_config)
        assert hook.calls.count("start") == 2
        assert hook.calls.count("end") == 2


class TestHooksCanBeRegisteredInProcess:
    """Entry points were the only way in, so `tests/unit/test_hooks.py` reached
    into `manager.hooks` directly - twice. Every other extension point in
    heldtospec has a `register`."""

    def test_a_registered_hook_receives_events(self, clean_executor, runnable_config):
        hook = _Recording()
        _run(clean_executor, runnable_config, hook)
        assert hook.calls == ["start", "task_start", "end"]

    def test_registering_a_non_hook_is_refused(self, clean_executor):
        with pytest.raises(TypeError, match="PipelineHook"):
            clean_executor.hook_manager.register(object())

    def test_registering_the_class_rather_than_an_instance_is_refused(
        self, clean_executor
    ):
        """The easy mistake, and `hooks.append` accepted it silently."""
        with pytest.raises(TypeError, match="PipelineHook"):
            clean_executor.hook_manager.register(_Recording)


def test_runner_terminal_hook_receives_the_exact_public_result_instance():
    """Production hooks and callers must observe one canonical object."""
    execution = RunResult(
        status=ExecutionStatus.SUCCESS,
        tasks=[
            TaskResult(
                task_name="t",
                status=ExecutionStatus.SUCCESS,
                records=[{"metric": "m", "value": 1}],
            )
        ],
        start_time=1.0,
        end_time=2.0,
    )
    pipeline_executor = MagicMock()
    pipeline_executor.execute.return_value = execution
    cfg = RootConfig(
        analysis_tasks=[
            AnalysisTask(
                name="t",
                dataset="ds",
                scope="each_column",
                columns={"a": []},
            )
        ]
    )

    action_results = []
    plan = MagicMock()
    plan.plan_id = "test-plan"
    plan.materialize_config.return_value = cfg.model_copy(deep=True)
    plan.source_frames.return_value = {}
    with (
        patch("heldtospec.cli.runner.PipelineExecutor", return_value=pipeline_executor),
        patch("heldtospec.cli.runner.build_execution_plan", return_value=plan),
    ):
        result = run_pipeline(
            cfg,
            result_actions=(
                ResultAction(
                    "output:test", lambda current: action_results.append(current)
                ),
            ),
        )

    assert action_results == [result]
    assert result.action_outcomes[0]["name"] == "output:test"
    pipeline_executor.hook_manager.on_pipeline_end.assert_called_once_with(result)


class _TerminalHook(PipelineHook):
    def __init__(self, calls, error=None):
        self.calls = calls
        self.error = error

    def on_pipeline_end(self, result):
        self.calls.append((self, result, list(result.action_outcomes)))
        if self.error is not None:
            raise self.error


def _hook_manager_without_entry_points():
    with patch.object(HookManager, "_load_plugins"):
        return HookManager()


def test_terminal_hooks_run_after_actions_and_record_their_outcomes():
    result = ValidationResult.from_pipeline(MagicMock(), 0)
    result.record_action("output:json", "success", required=True)
    calls = []
    manager = _hook_manager_without_entry_points()
    hook = _TerminalHook(calls)
    manager.register(hook)

    manager.on_pipeline_end(result)

    assert calls[0][1] is result
    assert calls[0][2][0]["name"] == "output:json"
    assert result.action_outcomes[-1]["name"].endswith("._TerminalHook")
    assert result.action_outcomes[-1]["status"] == "success"


def test_one_failing_terminal_hook_does_not_hide_end_from_the_next_hook():
    result = ValidationResult.from_pipeline(MagicMock(), 0)
    calls = []
    manager = _hook_manager_without_entry_points()
    manager.register(_TerminalHook(calls, ValueError("broken hook")))
    manager.register(_TerminalHook(calls))

    manager.on_pipeline_end(result)

    assert len(calls) == 2
    assert [item["status"] for item in result.action_outcomes] == [
        "failure",
        "success",
    ]


def test_terminal_hook_interrupt_is_deferred_until_every_hook_gets_end():
    result = ValidationResult.from_pipeline(MagicMock(), 0)
    calls = []
    manager = _hook_manager_without_entry_points()
    manager.register(_TerminalHook(calls, KeyboardInterrupt()))
    manager.register(_TerminalHook(calls))

    with pytest.raises(KeyboardInterrupt):
        manager.on_pipeline_end(result)

    assert len(calls) == 2
    assert manager.end_notified is True
    assert result.exit_code == 9
