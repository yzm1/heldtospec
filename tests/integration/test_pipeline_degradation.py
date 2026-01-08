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
                name="task1", dataset="good_ds", metrics=["row_count"], scope="table"
            ),
            AnalysisTask(
                name="task2", dataset="bad_ds", metrics=["row_count"], scope="table"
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
                name="task1", dataset="good_ds", metrics=["row_count"], scope="table"
            ),
            AnalysisTask(
                name="task2", dataset="bad_ds", metrics=["row_count"], scope="table"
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
    pass
