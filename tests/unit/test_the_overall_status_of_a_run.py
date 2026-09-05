"""SUCCESS, FAILURE or PARTIAL: the three-way verdict for a whole run.

`PipelineExecutor._overall_status` decides which of the three a run reports,
and that decision reaches the `ValidationResult` handed to hooks and to every
configured output. It is a pure function of three inputs -- the task results,
the global errors, and the resilient executor's counters -- and a mutation
baseline on `pipeline_executor.py` left every one of its comparisons alive at
61.2%, the lowest score of any module measured here.

The distinctions it draws are all easy to state and none of them were held:

  * a run with nothing wrong is SUCCESS;
  * a skipped task is not a failed one, so it must not turn a clean run red;
  * a global error is a failure even when every task succeeded, because a
    global error is by definition not attributable to a task;
  * FAILURE is reserved for "nothing worked": some task succeeded, and the
    run is PARTIAL. This is the distinction a `>` becoming `>=` erases --
    `failure_count >= 0` is true of every run, so the verdict collapses to
    "did anything succeed", and a run whose only problem was a global error
    reports FAILURE where it should report PARTIAL.

PARTIAL is not cosmetic: it is exit code 6, and a caller that treats 6 as
"some results are usable" reads a different story from one told FAILURE.
"""

from __future__ import annotations

import pytest

from heldtospec.config.models import DegradationPolicy
from heldtospec.pipeline_executor import PipelineExecutor
from heldtospec.resilience import ResilientExecutor
from heldtospec.results import ExecutionStatus, TaskResult


def executor(successes: int = 0, failures: int = 0) -> ResilientExecutor:
    """A `ResilientExecutor` with its counters set the way a run would."""
    resilient = ResilientExecutor(DegradationPolicy())
    resilient.success_count = successes
    resilient.failure_count = failures
    return resilient


def task(name: str, status: ExecutionStatus) -> TaskResult:
    return TaskResult(task_name=name, status=status)


def verdict(tasks, global_errors, successes=0, failures=0) -> ExecutionStatus:
    return PipelineExecutor._overall_status(
        executor(successes, failures), tasks, global_errors
    )


class TestNothingWrong:
    def test_all_tasks_succeeded_is_success(self):
        tasks = [task("a", ExecutionStatus.SUCCESS), task("b", ExecutionStatus.SUCCESS)]

        assert verdict(tasks, [], successes=2) is ExecutionStatus.SUCCESS

    def test_no_tasks_at_all_is_success(self):
        """Vacuous, and deliberately so: an empty run has nothing to report as
        wrong. Whether it should have run nothing is a config question,
        answered before this point."""
        assert verdict([], []) is ExecutionStatus.SUCCESS

    def test_a_skipped_task_does_not_make_a_run_fail(self):
        """SKIPPED is excluded by name. Drop that exclusion and every run with
        a skipped slice stops reporting success."""
        tasks = [task("a", ExecutionStatus.SUCCESS), task("b", ExecutionStatus.SKIPPED)]

        assert verdict(tasks, [], successes=1) is ExecutionStatus.SUCCESS

    def test_only_skipped_tasks_is_still_success(self):
        assert verdict([task("a", ExecutionStatus.SKIPPED)], []) is (
            ExecutionStatus.SUCCESS
        )


class TestSomethingWentWrong:
    @pytest.mark.parametrize(
        "status",
        [ExecutionStatus.FAILURE, ExecutionStatus.ERROR, ExecutionStatus.PARTIAL],
    )
    def test_any_non_success_non_skipped_task_counts_as_a_failure(self, status):
        """The set is defined by exclusion, so every member is checked."""
        tasks = [task("a", ExecutionStatus.SUCCESS), task("b", status)]

        assert verdict(tasks, [], successes=1, failures=1) is ExecutionStatus.PARTIAL

    def test_a_global_error_fails_a_run_whose_tasks_all_succeeded(self):
        """A global error belongs to no task, so no task can report it."""
        tasks = [task("a", ExecutionStatus.SUCCESS)]

        assert verdict(tasks, ["could not write the report"], successes=1) is (
            ExecutionStatus.PARTIAL
        )


class TestFailureIsReservedForNothingWorking:
    """The line between exit 1 and exit 6."""

    def test_no_successes_and_a_failure_is_failure(self):
        tasks = [task("a", ExecutionStatus.FAILURE)]

        assert verdict(tasks, [], successes=0, failures=1) is ExecutionStatus.FAILURE

    def test_one_success_among_failures_is_partial(self):
        tasks = [task("a", ExecutionStatus.SUCCESS), task("b", ExecutionStatus.FAILURE)]

        assert verdict(tasks, [], successes=1, failures=1) is ExecutionStatus.PARTIAL

    def test_a_global_error_with_no_task_failures_is_partial(self):
        """The case `failure_count > 0` exists to catch.

        Nothing failed and nothing succeeded -- the run fell over before any
        task ran, and the only record of it is a global error. `>=` would
        report FAILURE here, which claims every task was tried and none
        worked. PARTIAL says what happened: the run is incomplete.
        """
        assert verdict([], ["config could not be resolved"], 0, 0) is (
            ExecutionStatus.PARTIAL
        )

    def test_the_counters_decide_it_not_the_task_list(self):
        """Same tasks, different counters, different verdict -- which is what
        makes the counters worth passing in at all."""
        tasks = [task("a", ExecutionStatus.FAILURE)]

        assert verdict(tasks, [], successes=0, failures=1) is ExecutionStatus.FAILURE
        assert verdict(tasks, [], successes=1, failures=1) is ExecutionStatus.PARTIAL
