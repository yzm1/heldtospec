"""One task failing is not the same as the run being aborted.

`PipelineExecutor` catches an exception from a task and then decides whether
to record it and carry on, or to stop the whole run and return what it has.
That decision is three clauses, and mutation left all three alive:

    already_recorded = any(item.task_name == task.name for item in results)
    is_abort = (
        isinstance(error, RuntimeError) and "Aborting" in str(error)
    ) or already_recorded

Each mutation changes *how much of the run happens*, which is about as
consequential as this module gets, and none of them changes anything a test
watching a single task would see:

  * `==` becoming `!=` makes `already_recorded` true as soon as any *other*
    task has a result, so the second task to fail aborts the run and every
    later task is silently never run;
  * `and` becoming `or` aborts on any RuntimeError at all, whatever it says;
  * `or` becoming `and` stops the deliberate abort signal working, so a
    degradation policy that asked to stop keeps going.

The observable is the number of task results: a run that carried on has one
per task, and a run that aborted stops where it stopped. Three tasks are used
throughout so that "stopped early" and "ran everything" are different numbers
rather than the same one.

Mutation score for `pipeline_executor.py`: 84 of 85, with this file and the
five beside it. The survivor is `isinstance(error, RuntimeError) and
"Aborting" in str(error)` becoming `or`, and it is equivalent -- by the shape
of the code rather than by sampling. That clause is the left operand of
`... or already_recorded`, and on every path that reaches this handler
`already_recorded` is true: `results.append(result)` runs immediately before
`_record_task_result`, and `_record_task_result` is the only statement in that
`try` which can raise an exception the generic handler sees. `_run_single_task`
catches everything itself except the three it re-raises, and those are taken by
the earlier `except`. So the expression is `X or True` whatever X is, and no
mutation of X can change it.

The second half of this file covers the neighbouring decision, which turns a
pipeline-level METRIC_ERROR into *this* task's status. It is the branch that
answers "some metrics failed -- was it mine?", and it was reported by a log
line that once read "Task completed with 0 metric errors".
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
from heldtospec.results import DegradationMode, ExecutionStatus

MEASURED = {"metric": "row_count", "column": None, "value": 5.0}
FAILED = {
    "metric": "row_count",
    "column": None,
    "value": "ERROR: boom",
    "error": "boom",
}


def config(task_count=3):
    cfg = MagicMock(spec=RootConfig)
    cfg.data_sources = [MagicMock(spec=DataSourceDefinition)]
    cfg.data_sources[0].name = "s"
    tasks = []
    for index in range(task_count):
        task = MagicMock(spec=AnalysisTask)
        task.name = f"t{index}"
        task.data_source_name = "s"
        task.scope = "table"
        task.scope_options = None
        tasks.append(task)
    cfg.analysis_tasks = tasks
    # A real policy rather than a MagicMock: an unset attribute on a mock is
    # another mock, and comparing a count against one decides the run's fate
    # by accident. Leaving `max_failure_percentage` mocked was enough to abort
    # after the first failure, which looked exactly like the defect this file
    # is about.
    cfg.degradation = DegradationPolicy(continue_on_error=True)
    return cfg


def run(cfg, behaviour, mode=DegradationMode.ALLOW_PARTIAL):
    """ALLOW_PARTIAL by default, because the question here is what the
    *abort clause* decides.

    Under the executor's default mode a single failure stops the run through
    the degradation policy instead, which is correct and is a different
    decision from the one under test -- the first draft of this file omitted
    the mode and measured that one by mistake.
    """
    with (
        patch("heldtospec.pipeline_executor.build_dataset", return_value=MagicMock()),
        patch("heldtospec.pipeline_executor.run_analysis_task", side_effect=behaviour),
    ):
        return PipelineExecutor(mode=mode).execute(cfg)


def failing_on_the_second(error: Exception):
    """Task 0 succeeds, task 1 raises, task 2 would succeed if it ran."""
    calls = {"n": 0}

    def behaviour(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise error
        return ([MEASURED], ExitCode.SUCCESS, [])

    return behaviour


class TestAnOrdinaryFailureDoesNotStopTheRun:
    def test_the_later_tasks_still_run(self):
        result = run(config(), failing_on_the_second(ValueError("boom")))

        assert len(result.tasks) == 3, (
            f"{len(result.tasks)} of 3 tasks produced a result; a single task "
            "failing aborted the run"
        )

    def test_a_runtime_error_that_says_nothing_about_aborting_is_ordinary(self):
        """The clause is `RuntimeError` *and* the word. Not either."""
        result = run(config(), failing_on_the_second(RuntimeError("boom")))

        assert len(result.tasks) == 3, (
            f"{len(result.tasks)} of 3 tasks produced a result; an ordinary "
            "RuntimeError was treated as an abort"
        )

    def test_the_failure_is_still_recorded(self):
        """Carrying on must not mean losing the error."""
        result = run(config(), failing_on_the_second(ValueError("boom")))

        failed = [task for task in result.tasks if not task.is_success]
        assert len(failed) == 1, [t.status for t in result.tasks]
        assert "boom" in (failed[0].error or "")


class TestTheAbortSignalStillWorks:
    """The other half: without it, "does not abort" could be true always.

    The signal cannot be injected as an exception from a task, because
    `_run_single_task` catches those itself and turns them into a failed
    TaskResult -- the first draft of this test tried that and proved nothing.
    It comes from the degradation policy: `ResilientExecutor.record_result`
    raises `RuntimeError("Aborting: Max failures (N) reached.")` once the
    budget is spent, from inside the loop's own try. So the branch is reached
    the way the product reaches it.
    """

    def test_exceeding_the_failure_budget_stops_the_run(self):
        cfg = config(task_count=4)
        cfg.degradation = DegradationPolicy(continue_on_error=True, max_failures=1)
        calls = {"n": 0}

        def behaviour(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] in (2, 3):
                raise ValueError("boom")
            return ([MEASURED], ExitCode.SUCCESS, [])

        result = run(cfg, behaviour)

        assert calls["n"] == 3, (
            f"the run made {calls['n']} task calls; the budget was spent after "
            "the third and the fourth task should never have started"
        )
        assert result.status is ExecutionStatus.FAILURE

    def test_a_budget_that_is_not_spent_lets_the_run_finish(self):
        """The control, so "stops the run" is about the budget and not about
        having any failure at all."""
        cfg = config(task_count=4)
        cfg.degradation = DegradationPolicy(continue_on_error=True, max_failures=5)
        calls = {"n": 0}

        def behaviour(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] in (2, 3):
                raise ValueError("boom")
            return ([MEASURED], ExitCode.SUCCESS, [])

        run(cfg, behaviour)

        assert calls["n"] == 4


class TestATaskIsNeverRecordedTwice:
    """The case where the two clauses of `is_abort` disagree.

    `results.append(result)` runs *before* `_record_task_result`, so by the
    time the generic handler sees an exception the failing task already has an
    entry. Under a strict policy `record_result` re-raises the task's own
    error -- a ValueError, not the "Aborting" RuntimeError -- so the left
    clause is false and `already_recorded` is what stops the run.

    Break either one and the handler falls through to appending a *second*
    entry for the same task: one FAILURE from `_run_single_task` and one ERROR
    from the handler. Every count derived from the results then double-counts
    that task, and the run reports more tasks than the config declared.

    The first task is used deliberately. With any other, `already_recorded` is
    true under both spellings of the comparison and the mutation is invisible.
    """

    def test_a_strict_run_stops_on_the_first_failure_without_duplicating_it(self):
        cfg = config(task_count=3)
        cfg.degradation = DegradationPolicy(continue_on_error=False)

        result = run(
            cfg,
            lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")),
            mode=DegradationMode.STRICT,
        )

        names = [task.task_name for task in result.tasks]
        assert names == ["t0"], names
        assert len(names) == len(set(names)), f"a task was recorded twice: {names}"

    def test_the_recorded_failure_keeps_its_error(self):
        """Stopping must not cost the reason."""
        cfg = config(task_count=3)
        cfg.degradation = DegradationPolicy(continue_on_error=False)

        result = run(
            cfg,
            lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")),
            mode=DegradationMode.STRICT,
        )

        assert "boom" in (result.tasks[0].error or "")


class TestWhatAHookIsToldAboutAFailedTask:
    """`on_task_error` receives an Exception built from the task's message.

    `result.error or "Unknown failure"` is the fallback for a task that failed
    without saying why. Under `and` it becomes `None`, and the hook is handed
    `Exception(None)` -- which stringifies to "None" and tells a hook author
    writing an incident report precisely nothing.
    """

    def test_a_failure_with_no_message_still_says_something(self):
        from heldtospec.resilience import ResilientExecutor
        from heldtospec.results import TaskResult

        class Spy:
            def __init__(self):
                self.errors = []

            def on_task_error(self, task, error):
                self.errors.append(str(error))

        executor = PipelineExecutor()
        spy = Spy()
        executor.hook_manager.hooks.append(spy)
        task = MagicMock(spec=AnalysisTask)
        task.name = "t"

        executor._record_task_result(
            task,
            TaskResult(task_name="t", status=ExecutionStatus.FAILURE, error=None),
            ResilientExecutor(DegradationPolicy(continue_on_error=True)),
        )

        assert spy.errors == ["Unknown failure"], spy.errors

    def test_a_failure_with_a_message_keeps_it(self):
        """The other half, so the fallback is a fallback rather than the
        only thing a hook ever hears."""
        from heldtospec.resilience import ResilientExecutor
        from heldtospec.results import TaskResult

        class Spy:
            def __init__(self):
                self.errors = []

            def on_task_error(self, task, error):
                self.errors.append(str(error))

        executor = PipelineExecutor()
        spy = Spy()
        executor.hook_manager.hooks.append(spy)
        task = MagicMock(spec=AnalysisTask)
        task.name = "t"

        executor._record_task_result(
            task,
            TaskResult(
                task_name="t", status=ExecutionStatus.FAILURE, error="orders.csv gone"
            ),
            ResilientExecutor(DegradationPolicy(continue_on_error=True)),
        )

        assert spy.errors == ["orders.csv gone"], spy.errors


class TestWhoseMetricErrorWasIt:
    """A pipeline-level METRIC_ERROR still has to be attributed to a task."""

    def test_a_task_whose_own_rows_are_clean_is_not_blamed(self):
        """The defect the code comments record: this produced the log line
        "Task completed with 0 metric errors"."""
        result = run(
            config(task_count=1),
            lambda *a, **k: ([MEASURED], ExitCode.METRIC_ERROR, []),
        )

        task = result.tasks[0]
        assert task.status is ExecutionStatus.SUCCESS, task.error
        assert task.error is None

    def test_a_task_with_some_failures_is_partial_and_counts_them(self):
        result = run(
            config(task_count=1),
            lambda *a, **k: ([MEASURED, MEASURED, FAILED], ExitCode.METRIC_ERROR, []),
        )

        task = result.tasks[0]
        assert task.status is ExecutionStatus.PARTIAL
        assert "1 metric errors" in (task.error or ""), task.error

    def test_a_task_with_only_failures_is_a_failure_and_counts_them(self):
        result = run(
            config(task_count=1),
            lambda *a, **k: ([FAILED, FAILED], ExitCode.METRIC_ERROR, []),
        )

        task = result.tasks[0]
        assert task.status is ExecutionStatus.FAILURE
        assert "2 metric errors" in (task.error or ""), task.error

    @pytest.mark.parametrize(
        ("exit_code", "expected"),
        [
            (ExitCode.THRESHOLD_VIOLATION, ExecutionStatus.FAILURE),
            (ExitCode.DATA_ERROR, ExecutionStatus.FAILURE),
            (ExitCode.SUCCESS, ExecutionStatus.SUCCESS),
        ],
    )
    def test_the_other_exit_codes_keep_their_own_meaning(self, exit_code, expected):
        """So that "METRIC_ERROR is special" is a statement about METRIC_ERROR
        rather than about every code."""
        result = run(config(task_count=1), lambda *a, **k: ([MEASURED], exit_code, []))

        assert result.tasks[0].status is expected
