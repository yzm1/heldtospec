from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from quivra.config import AnalysisTask, DataSourceDefinition, FileSource
from quivra.dag import build_dataset
from quivra.evaluator import yield_analysis_task_results


@pytest.fixture
def executor():
    with ThreadPoolExecutor(max_workers=2) as exe:
        yield exe


def test_build_dataset_parallel(executor):
    """Test that build_dataset uses the executor when provided."""
    ds = DataSourceDefinition(
        name="test_ds",
        files=[
            FileSource(path="file1.csv", alias="a"),
            FileSource(path="file2.csv", alias="b"),
        ],
        join=[],
    )

    mock_lf = pl.LazyFrame({"col": [1]})

    with patch("quivra.dag.load_source", return_value=mock_lf) as mock_load:
        # We need to mock the join logic or ensure it works with the mock_lf
        # Since join is empty, it should just return the first frame.

        result = build_dataset(ds, executor=executor)

        assert isinstance(result, pl.LazyFrame)
        assert mock_load.call_count == 2
        # Verify it was called with the correct arguments
        mock_load.assert_any_call(ds.files[0], retry_policy=None, sampling_config=None)
        mock_load.assert_any_call(ds.files[1], retry_policy=None, sampling_config=None)


def test_yield_analysis_task_results_parallel(executor):
    """Test that yield_analysis_task_results uses the executor when provided."""

    # Setup mock data
    df = pl.DataFrame({"group": ["A", "B"], "val": [1, 2]})

    task = AnalysisTask(
        name="test_task",
        dataset="test_ds",
        scope="per_group",
        columns={"val": ["basic_stats"]},
        group_by=["group"],
    )

    mock_result = [{"metric": "result", "task": "test_task"}]

    # Mock iterator yielding (slice, meta) tuples
    iterator = [
        (pl.DataFrame({"group": ["A"], "val": [1]}), {"group": "A"}),
        (pl.DataFrame({"group": ["B"], "val": [2]}), {"group": "B"}),
    ]

    # Mock _process_slice_safe instead of run_analysis_task
    with patch(
        "quivra.evaluator._process_slice_safe", return_value=mock_result
    ) as mock_run:
        results = list(yield_analysis_task_results(task, iterator, executor=executor))

        assert len(results) == 2
        assert mock_run.call_count == 2

        # Verify results structure
        for res in results:
            assert res["task"] == "test_task"
            assert res["metric"] == "result"


def test_yield_analysis_task_results_parallel_exception(executor):
    """Test exception handling in parallel execution."""

    df = pl.DataFrame({"group": ["A", "B"], "val": [1, 2]})

    task = AnalysisTask(
        name="test_task",
        dataset="test_ds",
        scope="per_group",
        columns={"val": ["basic_stats"]},
        group_by=["group"],
    )

    # Mock iterator
    iterator = [
        (pl.DataFrame({"group": ["A"], "val": [1]}), {"group": "A"}),
        (pl.DataFrame({"group": ["B"], "val": [2]}), {"group": "B"}),
    ]

    # Mock _process_slice_safe to return error for one group
    def side_effect(
        data_slice, meta_info, task_config, references_dict, streaming=False, batch_metrics=True
    ):
        # meta_info contains the group key
        if meta_info.get("group") == "A":
            return [{"metric": "error", "error": "Test Error", "slice_value": "A"}]
        return [{"metric": "result", "slice_value": "B"}]

    with patch(
        "quivra.evaluator._process_slice_safe", side_effect=side_effect
    ) as mock_run:
        results = list(yield_analysis_task_results(task, iterator, executor=executor))

        # Should get 2 results: one success, one error (returned as result)
        assert len(results) == 2

        error_results = [r for r in results if "error" in r]

        # Check error result
        assert len(error_results) == 1
        assert "Test Error" in error_results[0]["error"]
        assert error_results[0]["slice_value"] == "A"

        # Check success result
        success_results = [r for r in results if r["metric"] == "result"]
        assert len(success_results) == 1
        assert success_results[0]["slice_value"] == "B"
