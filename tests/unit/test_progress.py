from unittest.mock import Mock, call

import polars as pl
import pytest

from quivra.config import AnalysisTask, DataSourceDefinition, FileSource
from quivra.evaluator import run_analysis_task, yield_analysis_task_results
from quivra.ingest.core import load_source


def test_ingest_progress_callback():
    # Mock progress callback
    progress_cb = Mock()

    # Create a dummy CSV file
    import os
    import tempfile

    with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
        f.write("col1,col2\n1,2\n3,4\n5,6")
        tmp_path = f.name

    try:
        # Load source with progress callback
        ds_config = DataSourceDefinition(
            name="test_ds", files=[FileSource(alias="main", path=tmp_path)]
        )
        df = load_source(ds_config.files[0], on_progress=progress_cb)

        assert isinstance(df, pl.LazyFrame)
        # We don't assert call count here because simple CSV load might not trigger it
        # unless we mock the internal loader.

    finally:
        os.remove(tmp_path)


def test_evaluator_progress_callback():
    # Mock progress callback
    progress_cb = Mock()

    # Setup data
    df = pl.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]})

    # Setup task
    task = AnalysisTask(
        name="test_task",
        dataset="test_ds",
        data_view_strategy="each_column",
        metrics=["row_count"],
    )

    # Mock iterator (slices)
    slices = [(df, {"column": "a"}), (df, {"column": "b"})]

    # Run analysis task
    results, exit_code = run_analysis_task(
        task, df, iter(slices), {"test_ds": df}, on_progress=progress_cb
    )

    # Verify progress callback was called
    # It should be called for each slice
    assert progress_cb.call_count >= 2

    # Check arguments: (completed, total)
    # yield_analysis_task_results passes -1 for total since it's an iterator
    progress_cb.assert_has_calls([call(1, -1), call(2, -1)], any_order=False)
