"""What a shorthand in a config expands into, and what it must not overwrite.

`AnalysisTask.normalize_shorthands` is where the convenient spellings become
the canonical ones: `group_by:` on a task becomes `scope_options.group_by`,
`expr:` becomes an `expr_check` metric, `columns:` becomes `column_metrics`.
`config/models.py` measured 42 of 65, and the largest cluster of survivors was
in that one function.

Every expansion is guarded so it is idempotent -- pydantic re-validates a
model whenever one is rebuilt, and without the guard each pass would append
another copy. The guards read

    if "group_by" not in self.scope_options:
    if not has_expr:
    if not exists:

and removing any of those `not`s inverts the condition exactly: the expansion
happens only when it has *already* happened, and not when it is needed. A user
who wrote `group_by: [customer_id]` gets a grouped scope with no grouping, an
`expr:` that never becomes a check, and a `columns:` block that produces no
column rules.

Nothing raises. The config validates, the run succeeds, and the checks the
user asked for were never created -- which is the worst shape a config bug can
take, because the report looks like a clean pass over the whole dataset.

Both directions are asserted for each: the shorthand expands when nothing is
there, and it does *not* overwrite an explicit `scope_options` that says
something different. The second is what makes the guard a precedence rule
rather than a de-duplication trick, and it is the half a de-duplication-shaped
test would miss.
"""

from __future__ import annotations

import pydantic
import pytest

from heldtospec.config.models import (
    AnalysisTask,
    DocumentCheck,
    _carry_forward,
    _metric_names,
)

BASE = {"name": "daily", "dataset": "orders", "scope": "whole_table"}
GROUPED = {"name": "daily", "dataset": "orders", "scope": "grouped"}


class TestTheScopeShorthands:
    """Four fields that move into `scope_options`."""

    @pytest.mark.parametrize(
        ("field", "value", "key"),
        [
            ("group_by", ["customer_id"], "group_by"),
            ("order_by", ["created_at"], "order_by"),
            ("sample_size", 500, "n"),
            ("sample_seed", 7, "seed"),
        ],
    )
    def test_it_reaches_the_scope_options(self, field: str, value, key: str):
        task = AnalysisTask(**GROUPED, **{field: value})

        assert task.scope_options[key] == value

    @pytest.mark.parametrize(
        ("field", "shorthand", "key", "explicit"),
        [
            ("group_by", ["from_shorthand"], "group_by", ["from_options"]),
            ("order_by", ["from_shorthand"], "order_by", ["from_options"]),
            ("sample_size", 1, "n", 999),
            ("sample_seed", 1, "seed", 999),
        ],
    )
    def test_an_explicit_scope_option_is_not_overwritten(
        self, field: str, shorthand, key: str, explicit
    ):
        """The guard is a precedence rule, not just de-duplication: whoever
        wrote the long form meant it."""
        task = AnalysisTask(
            **GROUPED, **{field: shorthand}, scope_options={key: explicit}
        )

        assert task.scope_options[key] == explicit

    def test_all_four_can_expand_at_once(self):
        task = AnalysisTask(
            **GROUPED,
            group_by=["c"],
            order_by=["t"],
            sample_size=10,
            sample_seed=7,
        )

        assert task.scope_options == {
            "group_by": ["c"],
            "order_by": ["t"],
            "n": 10,
            "seed": 7,
        }

    def test_a_field_left_unset_adds_nothing(self):
        """Non-vacuity: the expansion is driven by the shorthand being
        present, not by the key being absent."""
        assert AnalysisTask(**BASE).scope_options == {}


class TestTheExpressionShorthand:
    """`expr:` becomes an `expr_check` metric, exactly once."""

    def test_it_becomes_a_metric(self):
        task = AnalysisTask(**BASE, expr="total > 0")

        assert [(m.name, m.parameters) for m in task.default_metrics] == [
            ("expr_check", {"expression": "total > 0"})
        ]

    def test_revalidating_the_model_does_not_add_it_twice(self):
        """pydantic re-runs `mode="after"` validators whenever a model is
        rebuilt, and configs are rebuilt -- by inheritance merging, by
        `model_validate` on a dumped config, by the loader."""
        task = AnalysisTask(**BASE, expr="total > 0")

        again = AnalysisTask.model_validate(task.model_dump())

        assert len(again.default_metrics) == 1

    def test_a_second_pass_does_not_lose_it_either(self):
        """The inverted guard's other half. De-duplication that fires when it
        should not is a missing check, which is quieter than a duplicate one."""
        task = AnalysisTask.model_validate(
            AnalysisTask.model_validate(
                AnalysisTask(**BASE, expr="total > 0").model_dump()
            ).model_dump()
        )

        assert any(m.name == "expr_check" for m in task.default_metrics)

    def test_a_different_expression_is_a_different_check(self):
        """The duplicate test compares the expression, not just the metric
        name. Comparing names alone would drop the second of two expressions
        on a task that declares one and inherits another."""
        task = AnalysisTask(**BASE, expr="total > 0")
        task.default_metrics.append(
            type(task.default_metrics[0])(
                name="expr_check", parameters={"expression": "qty > 0"}
            )
        )

        again = AnalysisTask.model_validate(task.model_dump())
        expressions = {
            m.parameters.get("expression")
            for m in again.default_metrics
            if m.name == "expr_check"
        }

        assert expressions == {"total > 0", "qty > 0"}

    def test_no_expression_adds_no_metric(self):
        assert AnalysisTask(**BASE).default_metrics == []


class TestTheColumnsShorthand:
    """`columns:` becomes `column_metrics`, exactly once."""

    def test_it_becomes_a_column_rule(self):
        task = AnalysisTask(**BASE, columns={"email": ["column_null_percentage"]})

        assert [(r.cols, r.metrics) for r in task.column_metrics] == [
            (["email"], ["column_null_percentage"])
        ]

    def test_revalidating_does_not_add_it_twice(self):
        task = AnalysisTask(**BASE, columns={"email": ["column_null_percentage"]})

        again = AnalysisTask.model_validate(task.model_dump())

        assert len(again.column_metrics) == 1

    def test_a_second_column_is_its_own_rule(self):
        task = AnalysisTask(
            **BASE,
            columns={"email": ["column_null_percentage"], "id": ["column_cardinality"]},
        )

        assert len(task.column_metrics) == 2

    def test_the_same_column_with_different_metrics_is_not_a_duplicate(self):
        """The existence test compares the metric list as well as the column,
        so a rule for the same column asking a different question survives."""
        task = AnalysisTask(**BASE, columns={"email": ["column_null_percentage"]})
        task.column_metrics.append(
            type(task.column_metrics[0])(cols=["email"], metrics=["column_cardinality"])
        )

        again = AnalysisTask.model_validate(task.model_dump())

        assert len(again.column_metrics) == 2


class TestTheNamesThresholdValidationIsCheckedAgainst:
    """`_metric_names` decides which thresholds refer to a real metric."""

    def test_it_reads_plain_strings(self):
        assert _metric_names(["row_count", "column_mean"]) == {
            "row_count",
            "column_mean",
        }

    def test_it_reads_parameterised_metrics(self):
        from heldtospec.config.models import ParameterizedMetric

        names = _metric_names(
            [ParameterizedMetric(name="expr_check", parameters={"expression": "a > 0"})]
        )

        assert names == {"expr_check"}

    @pytest.mark.parametrize("empty", [None, [], {}], ids=["none", "list", "dict"])
    def test_nothing_yields_nothing(self, empty):
        assert _metric_names(empty) == set()

    def test_a_populated_list_does_not_yield_nothing(self):
        """The guard's inversion returns an empty set for every real task, so
        threshold validation would find no metric to object to and every
        misspelled threshold would pass."""
        assert _metric_names(["row_count"]) != set()


class TestADocumentCheckWithEqualBounds:
    """`min == max` is the strictest check, not a contradiction.

    Third place in this codebase where a range refuses `min > max` and the
    comparison sits one step from also refusing equality -- after
    `RangeValidator` and `range_check`. All three now agree.
    """

    def test_equal_numeric_bounds_are_accepted(self):
        check = DocumentCheck(path="$.version", min=5, max=5)

        assert (check.min, check.max) == (5, 5)

    def test_crossed_numeric_bounds_are_refused(self):
        with pytest.raises(pydantic.ValidationError, match="min cannot be greater"):
            DocumentCheck(path="$.version", min=6, max=5)

    def test_equal_lengths_are_accepted(self):
        """A field required to be exactly three characters."""
        check = DocumentCheck(path="$.code", min_length=3, max_length=3)

        assert (check.min_length, check.max_length) == (3, 3)

    def test_crossed_lengths_are_refused(self):
        with pytest.raises(
            pydantic.ValidationError, match="min_length cannot be greater"
        ):
            DocumentCheck(path="$.code", min_length=4, max_length=3)


class TestCarryingAConfigSectionForward:
    """Inheritance merges field by field, and only for matching models."""

    def test_a_child_field_overrides_only_itself(self):
        """The defect the docstring records: overriding one number turned
        degradation mode off, moving a run from "continue and report partial
        success" to "stop at the first failure"."""
        from heldtospec.config.models import DegradationPolicy

        parent = DegradationPolicy(continue_on_error=True, max_failures=5)
        child = DegradationPolicy.model_validate({"max_failures": 99})

        merged = _carry_forward(parent, child)

        assert merged.max_failures == 99
        assert merged.continue_on_error is True, "the parent's explicit value"

    def test_with_no_parent_the_child_stands(self):
        from heldtospec.config.models import DegradationPolicy

        child = DegradationPolicy.model_validate({"max_failures": 99})

        assert _carry_forward(None, child) is child

    def test_two_different_types_do_not_merge(self):
        """Merging a `DegradationPolicy` into a `DocumentCheck` would produce
        a model whose fields came from two unrelated sections."""
        from heldtospec.config.models import DegradationPolicy

        later = DocumentCheck(path="$.a", min=1)

        assert _carry_forward(DegradationPolicy(), later) is later

    def test_a_plain_value_is_taken_whole(self):
        assert _carry_forward({"a": 1}, {"b": 2}) == {"b": 2}


class TestTheDuplicateTestsCompareContentNotJustName:
    """A shorthand must survive a *different* rule that shares its key.

    The first version of this file asserted that two `expr_check`s with
    different expressions both survive, and two rules for one column both
    survive -- and both assertions held under the mutation they were written
    for, because in each case the model already carried the shorthand's own
    output before the comparison ran. The mutants died to nothing.

    The shape that separates them is a task carrying a rule that shares the
    key and differs in content, with the shorthand still to be expanded: a
    task that *inherits* an `expr_check` and *declares* its own `expr:`, or
    inherits a column rule and declares `columns:` for that column. Under a
    loosened comparison the inherited one counts as the declared one, and what
    the user wrote in this file is dropped in favour of what they wrote in
    another.
    """

    def test_a_declared_expression_survives_an_inherited_one(self):
        from heldtospec.config.models import ParameterizedMetric

        task = AnalysisTask(
            **BASE,
            expr="total > 0",
            default_metrics=[
                ParameterizedMetric(
                    name="expr_check", parameters={"expression": "quantity > 0"}
                )
            ],
        )

        expressions = sorted(
            m.parameters.get("expression")
            for m in task.default_metrics
            if m.name == "expr_check"
        )

        assert expressions == ["quantity > 0", "total > 0"]

    def test_a_declared_column_rule_survives_a_different_one(self):
        from heldtospec.config.models import ColumnMetricRule

        task = AnalysisTask(
            **BASE,
            columns={"email": ["column_null_percentage"]},
            column_metrics=[
                ColumnMetricRule(cols=["email"], metrics=["column_cardinality"])
            ],
        )

        assert sorted(tuple(r.metrics) for r in task.column_metrics) == [
            ("column_cardinality",),
            ("column_null_percentage",),
        ]

    def test_an_identical_rule_is_still_not_duplicated(self):
        """The other half: content that matches exactly is the case the guard
        exists for, and it must still be recognised."""
        from heldtospec.config.models import ColumnMetricRule

        task = AnalysisTask(
            **BASE,
            columns={"email": ["column_null_percentage"]},
            column_metrics=[
                ColumnMetricRule(cols=["email"], metrics=["column_null_percentage"])
            ],
        )

        assert len(task.column_metrics) == 1


class TestValidatorsAttachedToAColumn:
    """`column_validators` is a mapping of mappings, built one column at a time."""

    @staticmethod
    def _task(**kwargs) -> AnalysisTask:
        from heldtospec.config.models import ValidatorConfig

        return AnalysisTask(
            **BASE,
            column_validators={
                "email": {"m1": ValidatorConfig(type="max", params={"max_value": 0})},
                "id": {"m2": ValidatorConfig(type="min", params={"min_value": 1})},
                **kwargs,
            },
        )

    def test_each_column_gets_its_own_entry(self):
        """Inverting the guard that creates a column's dictionary means the
        first validator for each column has nowhere to go."""
        _global, per_column = self._task().get_effective_validators()

        assert sorted(per_column) == ["email", "id"]
        assert sorted(per_column["email"]) == ["m1"]

    def test_a_task_with_no_column_validators_yields_none(self):
        _global, per_column = AnalysisTask(**BASE).get_effective_validators()

        assert per_column == {}


class TestMergingMetricPackages:
    """A package name that is not a name must not reach the loader."""

    @staticmethod
    def _merged(*package_lists) -> set[str]:
        from heldtospec.config.models import RootConfig

        configs = [
            RootConfig(data_sources=[], analysis_tasks=[], metric_packages=list(names))
            for names in package_lists
        ]
        return set(RootConfig.merge(*configs).metric_packages)

    def test_an_empty_name_is_dropped(self):
        """The model accepts `metric_packages: ["ok", ""]` -- a trailing YAML
        list item is enough to produce one -- so the guard here is the last
        thing between it and an `import ""`."""
        assert self._merged(["ok", ""]) == {"ok"}

    def test_real_names_from_several_configs_are_kept(self):
        """Non-vacuity: the guard must not be dropping everything."""
        assert self._merged(["a"], ["b", "a"]) == {"a", "b"}

    def test_the_model_lets_an_empty_string_through(self):
        """Stated because it is why the guard is not merely defensive: if the
        model rejected it, this branch would be unreachable and the mutant
        equivalent."""
        from heldtospec.config.models import RootConfig

        config = RootConfig(
            data_sources=[], analysis_tasks=[], metric_packages=["ok", ""]
        )

        assert "" in config.metric_packages


# Two survivors are left alive in `RootConfig.merge`, both `cfg_idx + 1` inside
# a `logger.debug` line that names which config in a chain overrode a data
# source or a task. The index is one-based for a human reading the log, and
# the mutation makes the first config report as "source 0" -- wrong, and
# visible only to somebody already running at debug level and already reading
# that line.
#
# Pinning it would mean asserting the text of a debug message, which is the
# same trade `validation/thresholds.py` records for its own log-only survivor.
# `docs/TESTING_STRATEGY.md` states the rule this follows: a score is
# evidence, and forcing one by killing survivors that hold nothing is the same
# error one level up. What the merge *does* -- last config wins, per data
# source and per task -- is asserted by `test_config_inheritance.py`.
