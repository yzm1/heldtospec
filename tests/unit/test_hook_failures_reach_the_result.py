"""A hook that breaks must be visible to whoever reads the result.

`HookManager` catches everything a hook raises, which is right - a broken
third-party hook should not take down a validation run. But only
`on_pipeline_end` recorded the failure into `result.action_outcomes`. The other
five events produced a `WARNING` and nothing else, so a hook that failed during
`on_task_start` was invisible to every consumer of the result, on a run that
otherwise reported success.

The asymmetry had a real cause rather than being an oversight: the earlier
events fire before a `ValidationResult` exists, so there was nowhere to record
them. They are now held and flushed at `on_pipeline_end`, which is the first
point where somewhere exists.

That the project already records the *last* hook's failure is what makes this a
defect and not a design choice - `on_pipeline_end` shows what the intended
behaviour is, and five of six events did not have it.
"""

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.errors import ExitCode
from heldtospec.hooks.base import PipelineHook
from heldtospec.hooks.manager import HookManager


class BreaksEverywhere(PipelineHook):
    def on_pipeline_start(self, config):
        raise RuntimeError("start boom")

    def on_task_start(self, task):
        raise RuntimeError("task boom")

    def on_task_success(self, task, result):
        raise RuntimeError("success boom")

    def on_pipeline_end(self, result):
        raise RuntimeError("end boom")


class Healthy(PipelineHook):
    pass


def _manager(hooks):
    """Built without `__init__`, which would load entry-point plugins."""
    manager = HookManager.__new__(HookManager)
    manager.hooks = list(hooks)
    manager.end_notified = False
    manager._deferred_failures = []
    return manager


def _result():
    return ValidationResult.from_pipeline(
        pl.DataFrame({"metric": ["m"], "value": [1.0], "passed": [True]}),
        ExitCode.SUCCESS,
        [],
    )


def _drive(hooks):
    manager = _manager(hooks)
    manager.on_pipeline_start(None)
    manager.on_task_start(None)
    manager.on_task_success(None, None)
    result = _result()
    manager.on_pipeline_end(result)
    return result


def test_a_broken_hook_does_not_stop_the_run():
    """The premise. If a hook failure propagated, the rest of this file would be
    describing different behaviour entirely."""
    result = _drive([BreaksEverywhere()])
    assert result.passed is True


@pytest.mark.parametrize(
    "event", ["on_pipeline_start", "on_task_start", "on_task_success"]
)
def test_an_early_failure_reaches_the_result(event):
    outcomes = _drive([BreaksEverywhere()]).action_outcomes
    names = [outcome["name"] for outcome in outcomes]
    assert any(name.endswith(f":{event}") for name in names), (
        f"{event} failed and left no trace in the result: {names}"
    )


def test_the_end_failure_is_still_recorded():
    """The one that already worked, pinned so the change cannot lose it."""
    outcomes = _drive([BreaksEverywhere()]).action_outcomes
    assert any(outcome["error"] == "end boom" for outcome in outcomes), outcomes


def test_the_failure_carries_its_message():
    """A recorded failure with no reason is barely better than none."""
    outcomes = _drive([BreaksEverywhere()]).action_outcomes
    messages = {outcome["error"] for outcome in outcomes}
    assert {"start boom", "task boom", "success boom", "end boom"} <= messages


def test_a_healthy_hook_records_no_failure():
    """Over-reporting would be its own defect."""
    outcomes = _drive([Healthy()]).action_outcomes
    assert all(outcome["status"] != "failure" for outcome in outcomes), outcomes


def test_failures_do_not_leak_between_runs():
    """The buffer is cleared at flush. A second run through the same manager
    must not re-report the first run's failures - a stale outcome attached to a
    later result is worse than none, because it looks current."""
    manager = _manager([BreaksEverywhere()])
    manager.on_pipeline_start(None)
    first = _result()
    manager.on_pipeline_end(first)

    second = _result()
    manager.on_pipeline_end(second)

    first_names = [outcome["name"] for outcome in first.action_outcomes]
    second_names = [outcome["name"] for outcome in second.action_outcomes]
    assert any(name.endswith(":on_pipeline_start") for name in first_names)
    assert not any(name.endswith(":on_pipeline_start") for name in second_names), (
        f"the first run's failure was re-reported on the second: {second_names}"
    )
