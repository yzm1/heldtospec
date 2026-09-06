"""Two copies of "which metrics does this column get", made to agree.

`planning_bindings._columns_for_metric` decides, before any data is read,
which columns a `column_metrics` rule binds a metric to. `evaluation_results.
_metrics_for_col` decides, while the data is being read, which metrics a
column actually gets. They are the same question asked twice, and the
strategy document names their agreement as the property that matters --
*preflight/run agreement* -- but nothing checked it, and they disagreed.

Planning tried literal equality and then the regex. Evaluation chose between
the two by searching the pattern for a metacharacter, so a column whose
*name* contains one was only ever matched as a regex, against itself:

    pattern 'price(usd)', column 'price(usd)'
      planning   -> the metric is bound to the column
      evaluation -> no match; the column gets default_metrics instead

Preflight accepted the rule, the plan bound the metric, and the run computed
something else and exited 0. `price(usd)`, `a+b`, `rate%`, `col.1` are
ordinary headers in spreadsheet-exported CSV.

The fix was to give evaluation planning's rule. The test for it is a
differential one over a shared table, because that is what the defect was:
not a wrong answer in either function, but two functions answering
differently. Where a codebase renders one fact twice, the renderings should
check each other -- a one-sided test here would have passed against the bug,
since each implementation is self-consistent.

The table's rows are chosen so that a single rule cannot satisfy them all:
a plain name, a real regex, a name that *is* a metacharacter expression, and
a pattern that is a valid regex matching both itself and something else.
"""

from __future__ import annotations

import pytest

from heldtospec.config.models import AnalysisTask, ColumnMetricRule
from heldtospec.evaluation_results import (
    ERROR_METRIC_NAMES,
    _metrics_for_col,
    _process_metric_result,
    _serialize_metric_value,
    is_error_record,
)
from heldtospec.metric_result import MetricResult
from heldtospec.planning_bindings import _columns_for_metric

#: (pattern, column, whether the rule should reach that column)
MATCHING = [
    ("amount", "amount", True),
    ("amount", "amount_usd", False),
    ("amount_.*", "amount_usd", True),
    ("amount_.*", "revenue", False),
    ("price(usd)", "price(usd)", True),
    # `price(usd)` is also a valid regex -- a group around `usd` -- so it
    # matches the literal name *and* `priceusd`. That is the price of the
    # literal-first rule, and it is the union rather than a choice.
    ("price(usd)", "priceusd", True),
    ("a+b", "a+b", True),
    ("a+b", "aab", True),
    ("rate%", "rate%", True),
    ("v.1", "v.1", True),
    ("v.1", "vX1", True),
]


def _task(pattern: str) -> AnalysisTask:
    return AnalysisTask(
        name="t",
        dataset="d",
        scope="each_column",
        default_metrics=["row_count"],
        column_metrics=[ColumnMetricRule(cols=[pattern], metrics=["null_rate"])],
    )


class TestThePlanAndTheRunSelectTheSameColumns:
    @pytest.mark.parametrize(("pattern", "column", "expected"), MATCHING)
    def test_the_plan_binds_the_metric_where_the_rule_says(
        self, pattern: str, column: str, expected: bool
    ):
        task = _task(pattern)

        bound = column in _columns_for_metric(task, "null_rate", {}, [column, "other"])

        assert bound is expected

    @pytest.mark.parametrize(("pattern", "column", "expected"), MATCHING)
    def test_the_run_computes_the_metric_where_the_rule_says(
        self, pattern: str, column: str, expected: bool
    ):
        task = _task(pattern)

        computed = ("null_rate", {}) in _metrics_for_col(
            column, task.column_metrics, task.default_metrics
        )

        assert computed is expected

    @pytest.mark.parametrize(("pattern", "column", "_expected"), MATCHING)
    def test_and_so_they_agree(self, pattern: str, column: str, _expected: bool):
        """Stated separately from the two above on purpose. Those pin each
        implementation to a table a human wrote; this one holds them to each
        other, and keeps holding them if the table is ever extended for one
        of them and not the other."""
        task = _task(pattern)

        bound = column in _columns_for_metric(task, "null_rate", {}, [column, "other"])
        computed = ("null_rate", {}) in _metrics_for_col(
            column, task.column_metrics, task.default_metrics
        )

        assert bound == computed

    def test_a_column_matching_nothing_gets_the_defaults(self):
        task = _task("amount_.*")

        assert _metrics_for_col(
            "revenue", task.column_metrics, task.default_metrics
        ) == [("row_count", {})]

    def test_the_first_matching_rule_wins_and_replaces_the_defaults(self):
        """Two rules that both match, so the answer distinguishes 'first' from
        'last' and from 'all of them merged'."""
        task = AnalysisTask(
            name="t",
            dataset="d",
            scope="each_column",
            default_metrics=["row_count"],
            column_metrics=[
                ColumnMetricRule(cols=["amount_.*"], metrics=["null_rate"]),
                ColumnMetricRule(cols=["amount_usd"], metrics=["mean"]),
            ],
        )

        assert _metrics_for_col(
            "amount_usd", task.column_metrics, task.default_metrics
        ) == [("null_rate", {})]

    def test_a_metrics_parameters_travel_with_it(self):
        task = AnalysisTask(
            name="t",
            dataset="d",
            scope="each_column",
            default_metrics=[],
            column_metrics=[
                ColumnMetricRule(
                    cols=["amount"],
                    metrics=[{"name": "range_check", "parameters": {"min": 0}}],
                )
            ],
        )

        assert _metrics_for_col(
            "amount", task.column_metrics, task.default_metrics
        ) == [("range_check", {"min": 0})]


class TestWhichRowsCountAsAnError:
    """`is_error_record` drives the exit code, so each channel matters."""

    def test_an_error_field_is_an_error(self):
        assert is_error_record({"metric": "row_count", "error": "boom"})

    def test_an_error_prefixed_value_is_an_error(self):
        """The evaluator writes the message into `value` as well, and some
        paths carry only that."""
        assert is_error_record({"metric": "row_count", "value": "ERROR: boom"})

    def test_a_setup_failure_metric_name_is_an_error(self):
        for name in ERROR_METRIC_NAMES:
            assert is_error_record({"metric": name, "value": None})

    def test_a_clean_row_is_not(self):
        assert not is_error_record({"metric": "row_count", "value": 100.0})

    def test_a_value_that_merely_mentions_an_error_is_not(self):
        """The check is on the prefix, not on the word appearing anywhere --
        a string metric may legitimately return a value containing it."""
        assert not is_error_record({"metric": "column_max", "value": "no ERROR: here"})

    def test_an_empty_error_field_is_not_an_error(self):
        assert not is_error_record({"metric": "row_count", "value": 1.0, "error": ""})


class TestNormalisingAValueForTheResultsFrame:
    def test_a_scalar_passes_through_untouched(self):
        for value in (1, 1.5, "text", True, None):
            assert _serialize_metric_value("m", "t", value) == value

    def test_a_mapping_becomes_json(self):
        assert _serialize_metric_value("m", "t", {"a": 1}) == '{"a": 1}'

    def test_a_non_finite_inside_a_mapping_is_made_json_safe(self):
        """`json.dumps(..., allow_nan=False)` refuses infinity rather than
        emitting the bare token `Infinity`, which is not JSON and which no
        downstream reader parses. The fallback renders it as a string, so the
        result stays parseable and still says what the value was."""
        import json

        serialized = _serialize_metric_value("m", "t", {"a": float("inf")})

        assert json.loads(serialized) == {"a": "Infinity"}

    def test_an_unserialisable_object_becomes_its_string_form(self):
        assert _serialize_metric_value("m", "t", object()).startswith("<object")

    def test_an_error_result_carries_the_message_in_both_places(self):
        """`value` and `error` both hold it, because `is_error_record` reads
        either and different output formats read different ones."""
        record = _process_metric_result(
            "m", "t", MetricResult(value=None, error="boom")
        )

        assert record["value"] == "ERROR: boom"
        assert record["error"] == "boom"
        assert is_error_record({"metric": "m", **record})

    def test_a_clean_result_carries_no_error_key_at_all(self):
        record = _process_metric_result("m", "t", MetricResult(value=42.0))

        assert record["value"] == 42.0
        assert "error" not in record

    def test_details_are_kept_when_there_are_any(self):
        record = _process_metric_result(
            "m", "t", MetricResult(value=1.0, details={"nulls": 5})
        )

        assert record["details"] == {"nulls": 5}

    def test_empty_details_are_omitted_rather_than_stored_empty(self):
        record = _process_metric_result("m", "t", MetricResult(value=1.0, details={}))

        assert "details" not in record
