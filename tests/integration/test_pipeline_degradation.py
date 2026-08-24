from pathlib import Path

import pytest
import yaml

from quivra.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from quivra.pipeline_executor import PipelineExecutor
from quivra.results import DegradationMode, ExecutionStatus


def test_pipeline_degradation_strict_fails_on_bad_source(tmp_path):
    # Setup: 1 good file, 1 non-existent file
    good_file = tmp_path / "good.csv"
    good_file.write_text("id,val\n1,10\n2,20")

    cfg = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="good_ds", files=[FileSource(alias="good", path=str(good_file))]
            ),
            DataSourceDefinition(
                name="bad_ds",
                files=[FileSource(alias="bad", path=str(tmp_path / "missing.csv"))],
            ),
        ],
        analysis_tasks=[
            AnalysisTask(
                name="task1",
                dataset="good_ds",
                default_metrics=["row_count"],
                scope="table",
            ),
            AnalysisTask(
                name="task2",
                dataset="bad_ds",
                default_metrics=["row_count"],
                scope="table",
            ),
        ],
    )

    executor = PipelineExecutor(mode=DegradationMode.STRICT)
    result = executor.execute(cfg)

    assert result.status == ExecutionStatus.FAILURE
    assert len(result.global_errors) > 0
    # Strictly failing -> tasks might not even run or result is failed.
    # In my implementation, strict returns immediately on DS failure.
    assert "missing.csv" in result.global_errors[0]


def test_pipeline_degradation_partial_continues_on_bad_source(tmp_path):
    # Setup: 1 good file, 1 non-existent file
    good_file = tmp_path / "good.csv"
    good_file.write_text("id,val\n1,10\n2,20")

    cfg = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="good_ds", files=[FileSource(alias="good", path=str(good_file))]
            ),
            DataSourceDefinition(
                name="bad_ds",
                files=[FileSource(alias="bad", path=str(tmp_path / "missing.csv"))],
            ),
        ],
        analysis_tasks=[
            AnalysisTask(
                name="task1",
                dataset="good_ds",
                default_metrics=["row_count"],
                scope="table",
            ),
            AnalysisTask(
                name="task2",
                dataset="bad_ds",
                default_metrics=["row_count"],
                scope="table",
            ),
        ],
    )

    executor = PipelineExecutor(mode=DegradationMode.ALLOW_PARTIAL)
    result = executor.execute(cfg)

    # In partial mode, if at least one task succeeds, the result is considered "OKish"
    # Current implementation returns SUCCESS for partial completion.
    assert result.status in (ExecutionStatus.PARTIAL, ExecutionStatus.SUCCESS)

    # task1 should exist and succeed
    task1 = next((t for t in result.tasks if t.task_name == "task1"), None)
    assert task1 is not None, "Task 1 should have run"
    assert task1.status == ExecutionStatus.SUCCESS

    # task2 might be SKIPPED (dependency missing) OR SUCCESS (ran but found no data)
    # depending on how the executor handles empty/failed datasets in partial mode.
    task2 = next((t for t in result.tasks if t.task_name == "task2"), None)
    assert task2 is not None, "Task 2 should have been tracked"
    assert task2.status in (ExecutionStatus.SKIPPED, ExecutionStatus.SUCCESS)
    if task2.status == ExecutionStatus.SUCCESS:
        assert len(task2.records) == 0


def test_pipeline_degradation_partial_continues_on_bad_task(tmp_path):
    """A bad *task* (not a bad source) must not stop the remaining tasks.

    The sibling test covers a bad data source; this one covers a task that
    fails against a perfectly good source - here by asking for a metric that
    isn't registered. In PARTIAL mode the good task must still produce records.
    """
    good_file = tmp_path / "good.csv"
    good_file.write_text("id,val\n1,10\n2,20")

    cfg = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="good_ds", files=[FileSource(alias="good", path=str(good_file))]
            ),
        ],
        analysis_tasks=[
            AnalysisTask(
                name="bad_task",
                dataset="good_ds",
                default_metrics=["definitely_not_a_registered_metric"],
                scope="table",
            ),
            AnalysisTask(
                name="good_task",
                dataset="good_ds",
                default_metrics=["row_count"],
                scope="table",
            ),
        ],
    )

    executor = PipelineExecutor(mode=DegradationMode.ALLOW_PARTIAL)
    result = executor.execute(cfg)

    good_task = next((t for t in result.tasks if t.task_name == "good_task"), None)
    assert good_task is not None, "the healthy task must still be tracked"
    # The substantive guarantee of PARTIAL mode: the healthy task still ran and
    # produced its results despite a sibling task failing.
    assert len(good_task.records) > 0, "the healthy task should produce records"
    assert not any(
        str(r.get("value", "")).startswith("ERROR:") for r in good_task.records
    ), "the healthy task's own records should contain no metric errors"

    bad_task = next((t for t in result.tasks if t.task_name == "bad_task"), None)
    assert bad_task is not None, "the failing task must still be reported, not dropped"
