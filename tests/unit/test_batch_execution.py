from unittest.mock import MagicMock, patch

import polars as pl
import pytest

# Force import of basic metrics to register them
import heldtospec.metrics.basic_stats  # noqa: F401
from heldtospec.config import AnalysisTask
from heldtospec.evaluator import (
    _evaluate_batched_metrics,
    _evaluate_iterative_column_metrics,
)


class TestBatchExecution:
    def test_evaluate_batched_metrics_accepts_an_empty_batch(self):
        lf = pl.DataFrame({"value": [1]}).lazy()

        assert _evaluate_batched_metrics(lf, [], "test_task") == []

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

        # Spy on the module where both functions now live. `evaluator`
        # re-exports the name, but `_evaluate_iterative_column_metrics` calls
        # it from `evaluation_strategies`'s own namespace, so patching the
        # re-export would leave the real function running and this assertion
        # would be checking a mock nothing calls.
        with patch(
            "heldtospec.evaluation_strategies._evaluate_batched_metrics",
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


class TestNoBatchMetricsReachesTheSequentialPath:
    """`--no-batch-metrics` did nothing unless `--parallel` was also given.

    `yield_analysis_task_results` takes the flag and forwards it to
    `_process_slice_safe` - positionally in the executor branch, and not at
    all in the sequential one, where the parameter's own default of True then
    applied. The default path is the sequential one, so the documented escape
    hatch from batching was inert exactly where it was needed.
    """

    def _config(self):
        from heldtospec.config.models import (
            AnalysisTask,
            DataSourceDefinition,
            FileSource,
            RootConfig,
        )

        return RootConfig(
            data_sources=[
                DataSourceDefinition(
                    name="d", files=[FileSource(alias="main", path="d.csv")]
                )
            ],
            analysis_tasks=[
                AnalysisTask(
                    name="t", dataset="d", scope="each_column", checks=["column_max"]
                )
            ],
        )

    def _observed_flag(self, tmp_path, monkeypatch, requested):
        import polars as pl

        import heldtospec.evaluator as evaluator
        from heldtospec.cli.runner import run_pipeline
        from heldtospec.metric_loader import discover_and_load_all_metrics

        discover_and_load_all_metrics()
        pl.DataFrame({"a": [1, 2, 3]}).write_csv(tmp_path / "d.csv")
        monkeypatch.chdir(tmp_path)

        seen = []
        original = evaluator._process_slice_safe

        def spy(*args, **kwargs):
            import inspect

            bound = inspect.signature(original).bind(*args, **kwargs)
            bound.apply_defaults()
            seen.append(bound.arguments["batch_metrics"])
            return original(*args, **kwargs)

        monkeypatch.setattr(evaluator, "_process_slice_safe", spy)
        run_pipeline(self._config(), batch_metrics=requested)
        assert seen, "_process_slice_safe was never called"
        return seen

    def test_disabling_batching_is_honoured(self, tmp_path, monkeypatch):
        assert self._observed_flag(tmp_path, monkeypatch, False) == [False]

    def test_leaving_it_enabled_is_honoured(self, tmp_path, monkeypatch):
        assert self._observed_flag(tmp_path, monkeypatch, True) == [True]
