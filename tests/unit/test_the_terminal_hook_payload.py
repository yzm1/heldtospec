"""What a terminal hook is told when the run falls over, and when it is told.

`PipelineExecutor.execute` notifies `on_pipeline_end` exactly once, and there are
two paths to it: the ordinary one, and a handler for a `BaseException`
escaping the whole execution. The second is the one that matters to a hook
author -- it is the only notification they get when the pipeline itself broke
rather than the data -- and mutation left three of its decisions alive:

    if not self.defer_terminal_hooks and not self.hook_manager.end_notified:
        ...
    "duration_seconds": time.time() - started,          # twice, both survived

The guard is an `and` of two negations, which `or` turns into "notify unless
both", so a run that deferred its terminal hooks notifies anyway and the CLI's
own later notification becomes the second. The durations are the same
subtraction as everywhere else in this module, reporting a wall-clock instant
instead of an elapsed time when flipped -- and nobody had read them.

`defer_terminal_hooks` exists because the CLI runner adds baseline, history
and streaming outcomes before telling hooks anything, so a direct executor
user gets the event and a CLI user gets a later, fuller one. Notifying twice
would make a hook that writes a report write two.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from heldtospec.config.models import (
    AnalysisTask,
    DataSourceDefinition,
    DegradationPolicy,
    RootConfig,
)
from heldtospec.errors import ExitCode
from heldtospec.pipeline_executor import PipelineExecutor


class Spy:
    """Records every terminal notification it receives."""

    def __init__(self) -> None:
        self.results: list = []

    def on_pipeline_end(self, result) -> None:
        self.results.append(result)


def config():
    cfg = MagicMock(spec=RootConfig)
    cfg.data_sources = [MagicMock(spec=DataSourceDefinition)]
    cfg.data_sources[0].name = "s"
    task = MagicMock(spec=AnalysisTask)
    task.name = "t"
    task.data_source_name = "s"
    task.scope = "table"
    task.scope_options = None
    cfg.analysis_tasks = [task]
    cfg.degradation = DegradationPolicy(continue_on_error=True)
    return cfg


def run_and_break(executor):
    """Make the whole execution fail, not merely a task."""
    spy = Spy()
    executor.hook_manager.hooks.append(spy)
    with patch.object(
        PipelineExecutor, "_execute", side_effect=MemoryError("out of memory")
    ):
        with pytest.raises(MemoryError):
            executor.execute(config())
    return spy


class TestWhenTheRunItselfFallsOver:
    def test_the_hook_is_told(self):
        spy = run_and_break(PipelineExecutor())

        assert len(spy.results) == 1, (
            "a terminal hook heard nothing about a pipeline that crashed"
        )
        assert spy.results[0].exit_code == ExitCode.UNEXPECTED_ERROR

    def test_the_payload_names_the_exception(self):
        spy = run_and_break(PipelineExecutor())

        outcome = spy.results[0].task_outcomes[0]
        assert outcome["status"] == "error"
        assert "MemoryError" in outcome["error"]
        assert "out of memory" in outcome["error"]

    def test_the_reported_duration_is_an_elapsed_time(self):
        """A wall-clock instant is ~1.8e9 seconds. This is not that."""
        spy = run_and_break(PipelineExecutor())

        assert 0.0 <= spy.results[0].metadata["duration_seconds"] < 60.0

    def test_the_task_outcome_duration_is_an_elapsed_time_too(self):
        """A second copy of the same subtraction, in the same payload."""
        spy = run_and_break(PipelineExecutor())

        assert 0.0 <= spy.results[0].task_outcomes[0]["duration_seconds"] < 60.0


class TestWhoNotifiesTheTerminalHook:
    def test_a_deferring_executor_stays_quiet_on_a_clean_run(self):
        """The CLI runner defers so it can add baseline and history outcomes
        first. Notifying here as well would make a hook that writes a report
        write two."""
        executor = PipelineExecutor(defer_terminal_hooks=True)
        spy = Spy()
        executor.hook_manager.hooks.append(spy)

        with patch.object(PipelineExecutor, "_execute", return_value=MagicMock()):
            executor.execute(config())

        assert spy.results == [], "a deferring executor notified anyway"

    def test_a_direct_executor_does_notify(self):
        """The other half, so "stays quiet" is about deferring rather than
        about the hook never being called."""
        executor = PipelineExecutor()
        spy = Spy()
        executor.hook_manager.hooks.append(spy)

        with patch.object(
            PipelineExecutor, "_execute", return_value=_empty_run_result()
        ):
            executor.execute(config())

        assert len(spy.results) == 1


def _empty_run_result():
    from heldtospec.results import ExecutionStatus, RunResult

    return RunResult(
        status=ExecutionStatus.SUCCESS, tasks=[], start_time=0.0, end_time=0.1
    )
