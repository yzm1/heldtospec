"""`heldtospec.testing.helpers` shipped a mock that could never match and a
parameter that did nothing.

`mock_data_source(...).can_handle(...)` compared `source.type` against the mock's
name. `DataSourceDefinition` is `FileSource | DatabaseSource` and neither model
declares a `type` field, so the comparison was `None == name` for every possible
input - the mock could not claim any source. Its docstring example was not
runnable either: the union alias is not callable, so
`DataSourceDefinition(type="my_source")` raises `TypeError`.

`register_test_metric`'s `cleanup=True` was documented as "whether to
automatically clean up on test completion" and read by nothing - `ast` showed the
name never appears in the body, and ruff cannot flag it because `ARG001` is in
this project's ignore list.
"""

import ast
import pathlib

import polars as pl
import pytest

from heldtospec.config.models import DatabaseSource, FileSource
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.metric_result import MetricResult
from heldtospec.registry import _REGISTRY
from heldtospec.testing.helpers import (
    mock_data_source,
    mock_output_target,
    register_test_metric,
    unregister_test_metric,
)


class TestTheMockDataSourceCanActuallyMatch:
    @pytest.fixture
    def source(self):
        return mock_data_source("my_source", pl.DataFrame({"id": [1, 2, 3]}))

    def test_it_claims_a_source_with_the_matching_alias(self, source):
        assert source.can_handle(FileSource(alias="my_source", path="unused.csv"))

    def test_it_declines_a_different_alias(self, source):
        assert not source.can_handle(FileSource(alias="other", path="unused.csv"))

    def test_it_works_for_database_sources_too(self, source):
        assert source.can_handle(
            DatabaseSource(
                alias="my_source", connection_uri="sqlite://", query="select 1"
            )
        )

    def test_it_still_loads_the_data_it_was_given(self, source):
        assert (
            source.load(FileSource(alias="my_source", path="x.csv")).collect().height
            == 3
        )

    def test_no_source_model_has_the_attribute_it_used_to_match_on(self):
        """The reason it could never match."""
        for model in (FileSource, DatabaseSource):
            assert "type" not in model.model_fields, model.__name__

    def test_the_docstring_example_no_longer_calls_the_union_alias(self):
        doc = mock_data_source.__doc__ or ""
        # Scoped to the Examples block: the Notes above it quote the broken
        # call while explaining why it was broken.
        examples = doc[doc.index("Examples") :]
        assert "DataSourceDefinition(type=" not in examples
        assert "FileSource(alias=" in examples


class TestRegisterTestMetricCleansUp:
    def test_it_returns_something_that_undoes_the_registration(self):
        undo = register_test_metric("probe_new", lambda df: MetricResult(value=1.0))
        assert "probe_new" in _REGISTRY
        undo()
        assert "probe_new" not in _REGISTRY

    def test_cleanup_restores_a_shadowed_builtin(self):
        discover_and_load_all_metrics()
        original = _REGISTRY["row_count"].callable
        undo = register_test_metric(
            "row_count", lambda df: MetricResult(value=-999.0), cleanup=True
        )
        assert _REGISTRY["row_count"].callable is not original
        undo()
        assert _REGISTRY["row_count"].callable is original

    def test_cleanup_false_removes_rather_than_restores(self):
        discover_and_load_all_metrics()
        assert "row_count" in _REGISTRY
        # Reinstate the entry directly afterwards: discovery is idempotent, so
        # calling it again does NOT put back an entry this test deleted, and the
        # next test then has no builtin to shadow.
        saved = _REGISTRY["row_count"]
        try:
            undo = register_test_metric(
                "row_count", lambda df: MetricResult(value=-999.0), cleanup=False
            )
            undo()
            assert "row_count" not in _REGISTRY
        finally:
            _REGISTRY["row_count"] = saved

    def test_shadowing_an_existing_metric_is_announced(self, caplog):
        discover_and_load_all_metrics()
        with caplog.at_level("WARNING"):
            undo = register_test_metric("row_count", lambda df: MetricResult(value=1.0))
        undo()
        assert "already" in caplog.text

    def test_registering_a_fresh_name_is_silent(self, caplog):
        with caplog.at_level("WARNING"):
            undo = register_test_metric(
                "probe_quiet", lambda df: MetricResult(value=1.0)
            )
        undo()
        assert "already" not in caplog.text

    def test_the_cleanup_parameter_is_read(self):
        """It was accepted and never referenced; ARG001 is ignored here, so no
        linter could catch it."""
        tree = ast.parse(
            pathlib.Path("src/heldtospec/testing/helpers.py").read_text(
                encoding="utf-8"
            )
        )
        fn = next(
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef) and n.name == "register_test_metric"
        )
        names = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
        assert "cleanup" in names

    def test_unregister_still_works(self):
        register_test_metric("probe_unreg", lambda df: MetricResult(value=1.0))
        unregister_test_metric("probe_unreg")
        assert "probe_unreg" not in _REGISTRY


class TestTheMockOutputRecordsItsName:
    def test_the_name_is_not_discarded(self):
        assert mock_output_target("capture").output_name == "capture"

    def test_the_write_callback_still_fires(self):
        seen = []
        out = mock_output_target("capture", write_callback=lambda r, c: seen.append(r))
        out.write({"passed": True}, {"verbosity": "detailed"})
        assert seen == [{"passed": True}]

    def test_no_callback_is_harmless(self):
        mock_output_target("quiet").write({"passed": True}, {})
