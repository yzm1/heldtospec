"""What the run says when the plan it was handed does not contain a source.

`PipelineExecutor._execute` accepts pre-resolved sources from the planner.
When a task names a source the plan does not carry, the run records a global
error and skips every task that needed it -- and the text of that error is the
only thing anybody sees. Two decisions shape it and
both were alive after mutation:

    detail = (
        planned_source_errors.get(source.name)
        if planned_source_errors is not None
        else None
    )
    raise RuntimeError(
        detail or f"Execution plan has no resolved source '{source.name}'"
    )

The planner knows *why* it could not resolve a source -- a missing file, a
refused connection -- and passes that along. Drop either decision and the
specific reason is replaced by the generic sentence, which tells the reader a
source is missing from a structure they have never heard of, instead of
telling them their file is not there. Neither mutation fails anything: the run
still stops, with the same exception type, at the same moment.

The third case here is the data-source load duration. It reaches
`on_data_source_loaded`, which is how a hook reports where a slow run spent
its time, and nothing had read it.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import polars as pl

from heldtospec.config.models import (
    AnalysisTask,
    DataSourceDefinition,
    DegradationPolicy,
    RootConfig,
)
from heldtospec.pipeline_executor import PipelineExecutor


class LoadSpy:
    def __init__(self) -> None:
        self.loads: list[tuple[str, float]] = []

    def on_data_source_loaded(self, name, frame, duration) -> None:
        self.loads.append((name, duration))


def config():
    cfg = MagicMock(spec=RootConfig)
    source = MagicMock(spec=DataSourceDefinition)
    source.name = "orders"
    cfg.data_sources = [source]
    task = MagicMock(spec=AnalysisTask)
    task.name = "t"
    task.data_source_name = "orders"
    task.scope = "table"
    task.scope_options = None
    cfg.analysis_tasks = [task]
    cfg.degradation = DegradationPolicy(continue_on_error=True)
    return cfg


class TestAPlanMissingASource:
    def test_the_planners_own_reason_is_what_is_reported(self):
        """The reason the planner recorded, not a restatement of the symptom."""
        result = PipelineExecutor()._execute(
            config(),
            planned_sources={},
            planned_source_errors={"orders": "orders.csv: No such file or directory"},
        )

        reported = " ".join(result.global_errors)
        assert "No such file or directory" in reported, reported
        assert "Execution plan has no resolved source" not in reported, reported

    def test_the_task_that_needed_it_is_skipped_rather_than_failed(self):
        """It never ran, so it did not fail: SKIPPED is what keeps a missing
        source from being reported as a metric problem."""
        from heldtospec.results import ExecutionStatus

        result = PipelineExecutor()._execute(
            config(),
            planned_sources={},
            planned_source_errors={"orders": "orders.csv: No such file or directory"},
        )

        assert result.tasks[0].status is ExecutionStatus.SKIPPED

    def test_without_a_reason_the_generic_message_names_the_source(self):
        """The fallback still has to be actionable, so it names what is
        missing rather than only that something is."""
        result = PipelineExecutor()._execute(
            config(), planned_sources={}, planned_source_errors=None
        )

        assert "orders" in " ".join(result.global_errors)

    def test_an_error_map_silent_about_this_source_falls_back(self):
        """`planned_source_errors` present but with nothing for this source:
        the `.get` returns None and the fallback applies."""
        result = PipelineExecutor()._execute(
            config(), planned_sources={}, planned_source_errors={"other": "x"}
        )

        assert "Execution plan has no resolved source 'orders'" in " ".join(
            result.global_errors
        )


class TestTheLoadDurationReachesTheHook:
    def test_it_is_an_elapsed_time(self):
        """A wall-clock instant is ~1.8e9 seconds; an elapsed one is not.

        This is what a hook reports as "where the run spent its time", so a
        flipped subtraction makes every source look like it took fifty years.
        """
        executor = PipelineExecutor()
        spy = LoadSpy()
        executor.hook_manager.hooks.append(spy)

        with patch(
            "heldtospec.pipeline_executor.build_dataset",
            return_value=pl.LazyFrame({"id": [1]}),
        ):
            executor._execute(config())

        assert spy.loads, "no data source load was reported to the hook"
        name, duration = spy.loads[0]
        assert name == "orders"
        assert 0.0 <= duration < 60.0, duration
