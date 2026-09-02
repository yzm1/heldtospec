"""Evaluator failures and metric failures share one record predicate.

`run_analysis_task` set `has_metric_errors` on

    value.startswith("ERROR:") or metric in {EVALUATOR_SETUP_ERROR,
                                             SLICE_EVALUATION_ERROR}

while `pipeline_executor` and `cli/runner` used to re-derive it from the value
alone. A setup error's value need not start with "ERROR:", so those sites could
count an evaluator failure as a successful metric.
"""

import polars as pl
import pytest

from heldtospec.cli import run_pipeline
from heldtospec.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from heldtospec.errors import ExitCode
from heldtospec.evaluator import ERROR_METRIC_NAMES, is_error_record
from heldtospec.metric_loader import discover_and_load_all_metrics


class TestIsErrorRecord:
    @pytest.mark.parametrize("name", sorted(ERROR_METRIC_NAMES))
    def test_a_setup_error_row_is_an_error_whatever_its_value_says(self, name):
        record = {"metric": name, "value": "No handler for scope 'each_row'"}
        assert is_error_record(record)

    def test_an_error_prefixed_value_is_an_error(self):
        assert is_error_record({"metric": "row_count", "value": "ERROR: boom"})

    def test_an_ordinary_row_is_not(self):
        assert not is_error_record({"metric": "row_count", "value": 42})

    def test_a_row_whose_value_merely_mentions_error_is_not(self):
        assert not is_error_record({"metric": "col", "value": "no ERROR: here"})

    def test_a_missing_value_is_not_an_error(self):
        assert not is_error_record({"metric": "row_count"})


class TestBuiltInScopeDispatch:
    @pytest.fixture
    def csv(self, tmp_path):
        discover_and_load_all_metrics()
        path = tmp_path / "d.csv"
        pl.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]}).write_csv(path)
        return path

    def _cfg(self, csv, scope, *, options=None):
        return RootConfig(
            data_sources=[
                DataSourceDefinition(
                    name="d", files=[FileSource(alias="main", path=str(csv))]
                )
            ],
            analysis_tasks=[
                AnalysisTask(
                    name="t",
                    dataset="d",
                    scope=scope,
                    scope_options=options or {},
                    checks=["row_count"],
                )
            ],
        )

    def test_each_row_evaluates_the_selected_frame_once(self, csv):
        df, code, _ = run_pipeline(self._cfg(csv, "each_row"))
        assert code == ExitCode.SUCCESS
        assert df.select("metric", "value").rows() == [("row_count", 3)]

    def test_sampled_evaluates_the_sample(self, csv):
        df, code, _ = run_pipeline(
            self._cfg(csv, "sampled", options={"n": 2, "seed": 42})
        )
        assert code == ExitCode.SUCCESS
        assert df.select("metric", "value").rows() == [("row_count", 2)]

    def test_partitioned_evaluates_each_partition(self, csv):
        df, code, _ = run_pipeline(
            self._cfg(csv, "partitioned", options={"partition_by": "a"})
        )
        assert code == ExitCode.SUCCESS
        assert df["metric"].to_list() == ["row_count"] * 3
        assert df["value"].to_list() == [1, 1, 1]

    def test_a_healthy_run_still_exits_zero(self, csv):
        """The risk of the fix is failing runs that were fine."""
        df, code, _ = run_pipeline(self._cfg(csv, "each_column"))
        assert code == ExitCode.SUCCESS
        assert "EVALUATOR_SETUP_ERROR" not in df["metric"].to_list()


class TestEveryRecordErrorCheckUsesTheSharedPredicate:
    """Nine sites re-derived the test from the value alone; one did not."""

    def test_no_record_level_check_reimplements_it(self):
        """`is_error_record`'s own body is the one legitimate site, so the scan
        is by enclosing function rather than by line number."""
        import ast
        import pathlib

        offenders = []
        for rel in ("evaluator.py", "pipeline_executor.py", "cli/runner.py"):
            path = pathlib.Path("src/heldtospec") / rel
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for func in ast.walk(tree):
                if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if func.name == "is_error_record":
                    continue
                for node in ast.walk(func):
                    if (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "startswith"
                        and node.args
                        and isinstance(node.args[0], ast.Constant)
                        and node.args[0].value == "ERROR:"
                    ):
                        offenders.append(f"{rel}:{func.name}:{node.lineno}")
        assert not offenders, (
            f"record-level error checks not using is_error_record: {offenders}"
        )


class TestEveryRegisteredScopeCanResolveAnEvaluator:
    """Every built-in and capability-complete plugin scope must be executable."""

    def _gap(self):
        discover_and_load_all_metrics()
        from heldtospec.evaluator import _resolve_evaluation_handler
        from heldtospec.scopes.strategies.registry import _SCOPE_REGISTRY

        return {
            name
            for name in _SCOPE_REGISTRY
            if _resolve_evaluation_handler(name) is None
        }

    def test_every_registered_scope_resolves(self):
        assert not self._gap(), f"unrunnable scopes: {sorted(self._gap())}"

    def test_every_handler_has_a_registered_scope(self):
        from heldtospec.evaluator import EVALUATION_HANDLERS
        from heldtospec.scopes.strategies.registry import _SCOPE_REGISTRY

        discover_and_load_all_metrics()
        orphans = set(EVALUATION_HANDLERS) - set(_SCOPE_REGISTRY)
        assert not orphans, f"handlers for scopes nobody can select: {sorted(orphans)}"

    def test_a_full_frame_plugin_uses_the_capability_fallback(
        self, tmp_path, monkeypatch
    ):
        from heldtospec.scopes.strategies import EachRowScope
        from heldtospec.scopes.strategies.registry import _SCOPE_REGISTRY

        monkeypatch.setitem(_SCOPE_REGISTRY, "plugin_full_frame", EachRowScope)
        csv = tmp_path / "plugin.csv"
        pl.DataFrame({"value": [1, 2]}).write_csv(csv)
        config = RootConfig(
            data_sources=[
                DataSourceDefinition(
                    name="d", files=[FileSource(alias="main", path=str(csv))]
                )
            ],
            analysis_tasks=[
                AnalysisTask(
                    name="plugin",
                    dataset="d",
                    scope="plugin_full_frame",
                    checks=["row_count"],
                )
            ],
        )

        frame, code, _ = run_pipeline(config)

        assert code == ExitCode.SUCCESS
        assert frame.select("metric", "value").rows() == [("row_count", 2)]
