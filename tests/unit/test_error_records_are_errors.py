"""Two predicates decided whether a result row was an error, and they disagreed.

`run_analysis_task` set `has_metric_errors` on

    value.startswith("ERROR:") or metric in {EVALUATOR_SETUP_ERROR,
                                             SLICE_EVALUATION_ERROR}

while `pipeline_executor` (twice) and `cli/runner` (three times) re-derived it
from the value alone. A setup error's value is its message - "No handler for
scope 'each_row'" - which does not start with "ERROR:", so every one of those
sites counted it as a *successful* metric and the run reported nothing wrong:

    scope: each_row  ->  metrics=['EVALUATOR_SETUP_ERROR']  exit_code=0
"""

import polars as pl
import pytest

from quivra.cli import run_pipeline
from quivra.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from quivra.errors import ExitCode
from quivra.evaluator import ERROR_METRIC_NAMES, is_error_record
from quivra.metric_loader import discover_and_load_all_metrics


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


class TestASliceThatCouldNotBeEvaluatedFailsTheRun:
    @pytest.fixture
    def csv(self, tmp_path):
        discover_and_load_all_metrics()
        path = tmp_path / "d.csv"
        pl.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]}).write_csv(path)
        return path

    def _cfg(self, csv, scope):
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
                    columns={"a": ["column_null_percentage"]},
                )
            ],
        )

    def test_a_scope_with_no_handler_does_not_exit_zero(self, csv):
        """`each_row` is registered and documented; nothing evaluates it."""
        df, code, _ = run_pipeline(self._cfg(csv, "each_row"))
        assert "EVALUATOR_SETUP_ERROR" in df["metric"].to_list()
        assert code != ExitCode.SUCCESS, "every check was skipped and the run passed"

    def test_it_reports_a_metric_error(self, csv):
        _, code, _ = run_pipeline(self._cfg(csv, "each_row"))
        assert code == ExitCode.METRIC_ERROR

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
            path = pathlib.Path("src/quivra") / rel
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


class TestRegisteredScopesThatCannotRun:
    """Three of seventeen registered scopes have no evaluation handler. A config
    may select them, they pass capability validation, and evaluation then emits
    EVALUATOR_SETUP_ERROR. Pinned so a fourth is noticed."""

    KNOWN_WITHOUT_HANDLER = {"each_row", "partitioned", "sampled"}

    def _gap(self):
        discover_and_load_all_metrics()
        from quivra.evaluator import EVALUATION_HANDLERS
        from quivra.scopes.strategies.registry import _SCOPE_REGISTRY

        return set(_SCOPE_REGISTRY) - set(EVALUATION_HANDLERS)

    def test_the_gap_has_not_grown(self):
        new = self._gap() - self.KNOWN_WITHOUT_HANDLER
        assert not new, f"newly unrunnable scopes: {sorted(new)}"

    def test_the_known_ones_are_still_unrunnable(self):
        """If one gains a handler, remove it from KNOWN_WITHOUT_HANDLER."""
        fixed = self.KNOWN_WITHOUT_HANDLER - self._gap()
        assert not fixed, (
            f"these scopes now have handlers; drop them from the known list: {sorted(fixed)}"
        )

    def test_every_handler_has_a_registered_scope(self):
        from quivra.evaluator import EVALUATION_HANDLERS
        from quivra.scopes.strategies.registry import _SCOPE_REGISTRY

        discover_and_load_all_metrics()
        orphans = set(EVALUATION_HANDLERS) - set(_SCOPE_REGISTRY)
        assert not orphans, f"handlers for scopes nobody can select: {sorted(orphans)}"
