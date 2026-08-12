from unittest.mock import MagicMock, patch

import polars as pl
import pytest

# Force import of basic metrics to register them
import quivra.metrics.basic_stats  # noqa: F401
from quivra.config import AnalysisTask
from quivra.evaluator import (
    _evaluate_batched_metrics,
    _evaluate_iterative_column_metrics,
)
from quivra.registry import register


class TestBatchExecution:
    def test_evaluate_batched_metrics_direct(self):
        """
        Verify that _evaluate_batched_metrics correctly executes list of expressions
        and maps results back to the original request structure.
        """
        # Setup Data
        data = {"col_a": [1.0, 2.0, 3.0, None], "col_b": ["x", "y", "z", "x"]}
        lf = pl.DataFrame(data).lazy()

        # Define batch items: (col_name, metric_name, params, expr, meta_info)
        # 1. Mean of col_a
        expr1 = pl.col("col_a").mean()
        item1 = ("col_a", "column_mean", {}, expr1, {"scope": "all"})

        # 2. Null Count of col_a
        expr2 = pl.col("col_a").null_count()
        item2 = ("col_a", "null_count", {}, expr2, {"scope": "all"})

        # 3. Unique Count of col_b
        expr3 = pl.col("col_b").n_unique()
        item3 = ("col_b", "unique_count", {}, expr3, {"scope": "all"})

        batch_items = [item1, item2, item3]

        # Execute
        results = _evaluate_batched_metrics(lf, batch_items, "test_task")

        # Verify
        assert len(results) == 3

        # Result 1: Mean(1,2,3) = 2.0
        res1 = next(r for r in results if r["metric"] == "column_mean")
        assert res1["value"] == 2.0
        assert res1["column"] == "col_a"

        # Result 2: Null Count = 1
        res2 = next(r for r in results if r["metric"] == "null_count")
        assert res2["value"] == 1
        assert res2["column"] == "col_a"

        # Result 3: Unique Count(x, y, z, x) = 3
        res3 = next(r for r in results if r["metric"] == "unique_count")
        assert res3["value"] == 3
        assert res3["column"] == "col_b"

    def test_batching_integration_with_real_metrics(self):
        """
        Verify that _evaluate_iterative_column_metrics correctly identifies batchable metrics
        (like column_mean, column_null_percentage) and executes them via the batch path.
        """
        # Use real metrics that we know support batching
        # column_mean, column_null_percentage, column_sum, column_uniqueness_percentage

        data = {"val": [1, 2, 3, 4, 5, None]}
        lf = pl.DataFrame(data).lazy()

        # Setup Task Config
        task_config = MagicMock(spec=AnalysisTask)
        task_config.name = "test_batching"
        task_config.column_metrics = []
        # Apply checks to "val" column
        # Using default_metrics for simplicity, applied to all cols
        task_config.default_metrics = [
            "column_mean",
            "column_sum",
            "column_null_percentage",
            "column_uniqueness_percentage",
        ]

        meta = {"scope": "dataset"}

        # We need to spy on _evaluate_batched_metrics to ensure it was called
        with patch(
            "quivra.evaluator._evaluate_batched_metrics",
            wraps=_evaluate_batched_metrics,
        ) as mock_batch:
            results = _evaluate_iterative_column_metrics(
                slice_lf=lf, task_config=task_config, meta_info=meta, batch_metrics=True
            )

            # Assert batching was called
            assert mock_batch.called

            # Check arguments passed to batching
            args, _ = mock_batch.call_args
            batch_items = args[1]  # 2nd arg is batch_items
            assert len(batch_items) == 4  # All 4 are batchable

            # Check results
            assert len(results) == 4

            mean_res = next(r for r in results if r["metric"] == "column_mean")
            assert mean_res["value"] == 3.0

            sum_res = next(r for r in results if r["metric"] == "column_sum")
            assert sum_res["value"] == 15.0

            null_res = next(
                r for r in results if r["metric"] == "column_null_percentage"
            )
            # 1 null out of 6 rows = 1/6 * 100 = 16.666...
            assert pytest.approx(null_res["value"], 0.01) == 16.666

            uniq_res = next(
                r for r in results if r["metric"] == "column_uniqueness_percentage"
            )
            # Values: 1, 2, 3, 4, 5 (all unique). Non-null count = 5.
            # 5/5 * 100 = 100.0
            assert uniq_res["value"] == 100.0
