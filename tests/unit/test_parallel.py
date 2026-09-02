import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.config import AnalysisTask, DataSourceDefinition, FileSource
from heldtospec.dag import build_dataset
from heldtospec.evaluator import yield_analysis_task_results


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

    with patch("heldtospec.dag.load_source", return_value=mock_lf) as mock_load:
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
        "heldtospec.evaluator._process_slice_safe", return_value=mock_result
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
        data_slice,
        meta_info,
        task_config,
        references_dict,
        streaming=False,
        batch_metrics=True,
    ):
        # meta_info contains the group key
        if meta_info.get("group") == "A":
            return [{"metric": "error", "error": "Test Error", "slice_value": "A"}]
        return [{"metric": "result", "slice_value": "B"}]

    with patch("heldtospec.evaluator._process_slice_safe", side_effect=side_effect):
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


def test_parallel_slice_results_preserve_configured_order(executor):
    task = AnalysisTask(
        name="test_task",
        dataset="test_ds",
        scope="per_group",
        columns={"val": ["basic_stats"]},
        group_by=["group"],
    )
    iterator = [
        (pl.DataFrame({"val": [index]}), {"position": index}) for index in range(3)
    ]

    def finish_in_reverse_order(
        _data_slice,
        meta_info,
        _task_config,
        _references_dict,
        _streaming=False,
        _batch_metrics=True,
    ):
        time.sleep((2 - meta_info["position"]) * 0.02)
        return [{"position": meta_info["position"]}]

    with patch(
        "heldtospec.evaluator._process_slice_safe", side_effect=finish_in_reverse_order
    ):
        results = list(yield_analysis_task_results(task, iterator, executor=executor))

    assert [result["position"] for result in results] == [0, 1, 2]
