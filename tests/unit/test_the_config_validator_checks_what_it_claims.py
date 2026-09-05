"""Four checks in `validator.py` that ran but decided nothing.

`validator.py` answers "is this configuration coherent before we read any
data", and it is the best-held verdict module here: a mutation baseline killed
45 of 53 with no large cluster, which is what a well-tested surface looks like.
The eight survivors are the interesting part, because each is a check that
executes and cannot fail:

  * `(task.references or {})` becoming `and` yields `{}` for a task that *has*
    references, so cross-table reference validation is skipped precisely when
    there is something to validate.
  * `not _is_column_pattern(column) and column not in names` becoming `or`
    reports a regex selector as a missing column -- so `cols: ["^value.*$"]`,
    the documented way to select several, is rejected as a typo.
  * `name != "self"` dropping makes `self` a declared parameter of every
    class-based metric, so a config supplying nothing is told it is missing
    one.
  * `if not issues:` becoming `if issues:` inverts which configs are handed to
    the planner -- a clean config is never plan-checked, and a broken one is
    planned anyway.

Two survivors are left after this file and one of them is equivalent:
`name != "self"` in the *first* comprehension of `_signature_parameter_names`
only feeds `positional[0]`, and the first parameter of a metric is always the
positional data argument, so widening that list cannot change its head.
Measured rather than argued: the mutant and the original were run over all 86
registered metrics and returned identical parameter sets. `self` never reaches
a signature in any case, because every registered callable is a wrapper
function -- which is also why the same clause in the *second* comprehension is
not equivalent, and is killed here.

The last is the one with teeth. Plan-time validation is the phase that catches
what structure alone cannot, and skipping it for exactly the configs that
reach it is invisible: those configs are the ones that pass.
"""

from __future__ import annotations

import polars as pl

from heldtospec.config.models import AnalysisTask, ColumnMetricRule, RootConfig
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.validator import (
    _signature_parameter_names,
    _validate_task_columns,
    _validate_task_references,
    collect_config_issues,
)

SCHEMA = pl.Schema({"id": pl.Int64, "value1": pl.Float64, "value2": pl.Float64})

# The validator resolves metric names against the registry, so a module that
# never loads it sees every metric as unknown and every config as broken.
discover_and_load_all_metrics()


class TestCrossTableReferencesAreChecked:
    def test_a_reference_to_an_unknown_source_is_reported(self):
        issues: list = []
        task = AnalysisTask(
            name="t",
            dataset="s",
            scope="table",
            checks=["row_count"],
            references={"other": "nosuchsource"},
        )

        valid = _validate_task_references(task, ["s"], issues)

        assert valid is False
        assert issues, "a reference to an unknown data source went unreported"
        assert "nosuchsource" in issues[0].message

    def test_a_reference_to_a_real_source_is_accepted(self):
        issues: list = []
        task = AnalysisTask(
            name="t",
            dataset="s",
            scope="table",
            checks=["row_count"],
            references={"other": "s2"},
        )

        assert _validate_task_references(task, ["s", "s2"], issues) is True
        assert issues == []

    def test_a_near_miss_gets_a_suggestion(self):
        """The message is the whole output of this check."""
        issues: list = []
        task = AnalysisTask(
            name="t",
            dataset="s",
            scope="table",
            checks=["row_count"],
            references={"other": "custmers"},
        )

        _validate_task_references(task, ["customers"], issues)

        assert "Did you mean" in issues[0].message
        assert "customers" in issues[0].message

    def test_a_task_with_no_references_is_fine(self):
        issues: list = []
        task = AnalysisTask(name="t", dataset="s", scope="table", checks=["row_count"])

        assert _validate_task_references(task, ["s"], issues) is True
        assert issues == []


class TestAColumnSelectorIsNotATypo:
    """A regex in `cols` selects columns; it is not a column name to look up."""

    def test_a_regex_selector_is_not_reported_missing(self):
        issues: list = []
        task = AnalysisTask(
            name="t",
            dataset="s",
            scope="each_column",
            column_metrics=[
                ColumnMetricRule(cols=["^value.*$"], metrics=["column_mean"])
            ],
        )

        assert _validate_task_columns(task, {"s": SCHEMA}, issues) is True
        assert issues == [], [issue.message for issue in issues]

    def test_a_literal_column_that_does_not_exist_is_reported(self):
        """The other half: without it, "not reported" could be true always."""
        issues: list = []
        task = AnalysisTask(
            name="t",
            dataset="s",
            scope="each_column",
            column_metrics=[ColumnMetricRule(cols=["valeu1"], metrics=["column_mean"])],
        )

        assert _validate_task_columns(task, {"s": SCHEMA}, issues) is False
        assert "valeu1" in issues[0].message

    def test_a_literal_column_that_exists_is_accepted(self):
        issues: list = []
        task = AnalysisTask(
            name="t",
            dataset="s",
            scope="each_column",
            column_metrics=[ColumnMetricRule(cols=["value1"], metrics=["column_mean"])],
        )

        assert _validate_task_columns(task, {"s": SCHEMA}, issues) is True
        assert issues == []

    def test_a_regex_in_scope_options_is_not_reported_missing(self):
        """`scope_options.columns` repeats the check, so it repeats the rule.

        Held separately from the `column_metrics` case because it is a second
        copy of the same two-clause condition, and a copy is exactly what
        drifts.
        """
        issues: list = []
        task = AnalysisTask(
            name="t",
            dataset="s",
            scope="table",
            checks=["row_count"],
            scope_options={"columns": "^value.*$"},
        )

        _validate_task_columns(task, {"s": SCHEMA}, issues)

        assert issues == [], [issue.message for issue in issues]

    def test_the_same_rule_applies_to_scope_options(self):
        """`column_range` names columns too, and repeats the check."""
        issues: list = []
        task = AnalysisTask(
            name="t",
            dataset="s",
            scope="table",
            checks=["row_count"],
            scope_options={"columns": "value1,valeu2"},
        )

        _validate_task_columns(task, {"s": SCHEMA}, issues)

        assert issues, "a misspelled column in scope_options went unreported"
        assert "valeu2" in issues[0].message


class TestWhatCountsAsAMetricParameter:
    """`self`, `*args` and the data argument are not config options."""

    def test_a_class_based_metric_does_not_declare_self(self):
        names = _signature_parameter_names("column_null_percentage")

        assert names is not None
        assert "self" not in names, names

    def test_a_metric_taking_only_data_declares_nothing(self):
        assert _signature_parameter_names("row_count") == set()

    def test_a_real_parameter_is_declared(self):
        """Otherwise "declares nothing" could be true of every metric."""
        names = _signature_parameter_names("column_percentile")

        assert names == {"p"}, names

    def test_an_unknown_metric_cannot_be_introspected(self):
        assert _signature_parameter_names("no_such_metric_at_all") is None


class TestPlanValidationRunsForTheConfigsThatReachIt:
    def test_a_config_with_no_structural_issues_is_still_plan_checked(self, tmp_path):
        """The phase that catches what structure alone cannot.

        `scope: table` with `column_metrics` is structurally valid -- every
        name resolves -- and the planner refuses it. If plan validation only
        ran for configs that already had issues, this would come back clean.
        """
        data = tmp_path / "d.csv"
        data.write_text("id,value1\n1,2.0\n")
        config = RootConfig.model_validate(
            {
                "sources": [
                    {"name": "s", "files": [{"alias": "a", "path": str(data)}]}
                ],
                "validate": [
                    {
                        "name": "t",
                        "dataset": "s",
                        "scope": "table",
                        "column_metrics": [
                            {"cols": ["value1"], "metrics": ["column_mean"]}
                        ],
                    }
                ],
            }
        )

        issues = collect_config_issues(config)

        assert issues, "a config the planner refuses was reported as clean"

    def test_a_wholly_valid_config_reports_nothing(self, tmp_path):
        """The control: "issues is non-empty" must not be true of everything."""
        data = tmp_path / "d.csv"
        data.write_text("id,value1\n1,2.0\n")
        config = RootConfig.model_validate(
            {
                "sources": [
                    {"name": "s", "files": [{"alias": "a", "path": str(data)}]}
                ],
                "validate": [
                    {
                        "name": "t",
                        "dataset": "s",
                        "scope": "table",
                        "checks": ["row_count"],
                    }
                ],
            }
        )

        assert collect_config_issues(config) == []
