"""The preflight bindings, which until now no test named.

`planning_bindings.py` holds the six checks that decide, before any data is
read, whether a metric may bind to the scope and columns it was given. It is
the one module in the strategy's risk table with a reach of **0**: no test
file mentions it, and it was measured only through whatever `planning` tests
happened to walk over it.

That indirect reach turns out to hold 18 of 23 mutants, which is higher than
a module with no tests of its own has any right to score. The five it misses
are all in the same place -- the disjunctions -- and they are the clauses
where a wrong answer is silent rather than loud:

**Two of them decide whether a metric gets the arguments it declared.** The
binding check builds a call and asks `inspect.Signature.bind` whether it
would work. `references` and `streaming` are added conditionally, and the
condition has two halves: the task must supply the thing, and the metric must
be able to receive it. Collapse the guard one way and a metric that requires
`references` binds cleanly against a task that has none, so a config error
that preflight exists to catch surfaces at run time as a `TypeError` on real
data. Collapse it the other way and a correctly configured task is refused.

**Three decide which columns a rule reaches.** A `cols:` entry is matched
against the resolved columns twice, `column == pattern or
fullmatch(column)`, and the two halves cover different things: the regex half
is the ordinary case, and the literal half is the escape hatch for a column
whose *name* contains regex metacharacters. A column literally named `a+b`
does not match the pattern `a+b`. Require both halves and every ordinary
regex selector stops matching -- which does not fail quietly in
`_validate_column_bindings`, where it raises "matches no resolved column",
but does in `_columns_for_metric`, where it silently falls back to
`default_metrics` and the metric is computed on the wrong set of columns.

These are unit tests on private helpers, which is the right shape here: the
module is entirely private helpers, its callers are three levels of
`planning` away from the decision, and a reach of 0 is exactly the argument
for naming it directly.
"""

from __future__ import annotations

import re

import pytest

from heldtospec.config.models import AnalysisTask, ColumnMetricRule
from heldtospec.errors import ConfigError
from heldtospec.planning_bindings import (
    _columns_for_metric,
    _validate_column_bindings,
    _validate_metric_binding,
)


def _task(**overrides) -> AnalysisTask:
    return AnalysisTask(name="t", dataset="d", scope="each_column", **overrides)


def _needs_references(frame, references):
    """A metric that declares `references` and gives it no default."""


def _needs_streaming(frame, streaming):
    """A metric that declares `streaming` and gives it no default."""


def _takes_anything(frame, **kwargs):
    """A metric that absorbs whatever it is handed."""


class TestAMetricGetsTheArgumentsItDeclared:
    """Both halves of `task.references and (declared or **kwargs)`."""

    @staticmethod
    def _bind(task, metric, *, streaming=False):
        return _validate_metric_binding(
            task, metric, {}, streaming=streaming, predictor_target=False
        )

    def test_a_task_with_references_can_call_a_metric_that_requires_them(self):
        """The right half. Drop it and a correctly configured cross-table
        task is refused at preflight for a call that would have worked."""
        assert self._bind(_task(references={"other": "d2"}), _needs_references) is None

    def test_a_task_without_references_cannot(self):
        """The left half, and the one that matters: relax it and preflight
        supplies an empty `references` the task never configured, so the
        metric binds here and fails on real data instead."""
        with pytest.raises(ConfigError) as raised:
            self._bind(_task(), _needs_references)

        assert "_needs_references" in str(raised.value)
        assert "references" in str(raised.value)

    def test_a_metric_that_absorbs_kwargs_binds_either_way(self):
        """`**kwargs` is the other route through the right half."""
        assert self._bind(_task(references={"other": "d2"}), _takes_anything) is None
        assert self._bind(_task(), _takes_anything) is None

    def test_a_streaming_run_can_call_a_metric_that_requires_streaming(self):
        assert self._bind(_task(), _needs_streaming, streaming=True) is None

    def test_a_non_streaming_run_cannot(self):
        """Non-vacuity for the test above: the argument is supplied because
        the run is streaming, not because the parameter exists."""
        with pytest.raises(ConfigError) as raised:
            self._bind(_task(), _needs_streaming, streaming=False)

        assert "streaming" in str(raised.value)


class TestWhichColumnsAPatternReaches:
    """`column == pattern or fullmatch(column)`, in both places it appears."""

    def test_a_regex_selector_matches_the_columns_it_describes(self):
        task = _task(
            column_metrics=[ColumnMetricRule(cols=["amount_.*"], metrics=["null_rate"])]
        )

        assert _validate_column_bindings(task, ["amount_usd", "name"]) is None

    def test_a_column_named_like_a_regex_matches_itself(self):
        """Why the literal half exists. `a+b` as a pattern means one or more
        `a` followed by `b`, which the column *named* `a+b` does not match --
        so without the equality test, naming that column exactly is refused
        as matching nothing."""
        assert re.compile("a+b").fullmatch("a+b") is None

        task = _task(
            column_metrics=[ColumnMetricRule(cols=["a+b"], metrics=["null_rate"])]
        )

        assert _validate_column_bindings(task, ["a+b"]) is None

    def test_a_pattern_matching_nothing_is_refused(self):
        """Non-vacuity: the check still fires, and names the columns that
        were available so the reader can see the typo."""
        task = _task(column_metrics=[ColumnMetricRule(cols=["nope_.*"], metrics=["x"])])

        with pytest.raises(ConfigError) as raised:
            _validate_column_bindings(task, ["amount_usd"])

        assert "nope_.*" in str(raised.value)
        assert "amount_usd" in str(raised.value)

    def test_an_uncompilable_pattern_is_refused_as_a_pattern(self):
        """A distinct message from the one above: `[` is not a selector that
        matched nothing, it is not a selector."""
        task = _task(column_metrics=[ColumnMetricRule(cols=["["], metrics=["x"])])

        with pytest.raises(ConfigError) as raised:
            _validate_column_bindings(task, ["amount_usd"])

        assert "invalid column pattern" in str(raised.value)


class TestWhichColumnsAMetricIsComputedOn:
    """The same disjunction where failing it is silent rather than loud."""

    TASK = AnalysisTask(
        name="t",
        dataset="d",
        scope="each_column",
        default_metrics=["row_count"],
        column_metrics=[ColumnMetricRule(cols=["amount_.*"], metrics=["null_rate"])],
    )
    COLUMNS = ["amount_usd", "name"]

    def test_the_rules_metric_reaches_only_the_matched_columns(self):
        """Collapse the disjunction and this returns `()`: the rule stops
        matching, the column falls back to `default_metrics`, and the metric
        the config asked for is computed on nothing -- with no error."""
        assert _columns_for_metric(self.TASK, "null_rate", {}, self.COLUMNS) == (
            "amount_usd",
        )

    def test_the_default_metric_reaches_only_the_unmatched_ones(self):
        """The complement, and the reason the fixture uses two columns and
        two different metrics: a rule *replaces* the defaults for the columns
        it selects rather than adding to them, so the two answers partition
        the columns and neither can stand in for the other."""
        assert _columns_for_metric(self.TASK, "row_count", {}, self.COLUMNS) == (
            "name",
        )

    def test_no_columns_means_no_columns(self):
        assert _columns_for_metric(self.TASK, "null_rate", {}, []) == ()

    def test_a_metric_in_neither_list_reaches_nothing(self):
        assert _columns_for_metric(self.TASK, "mean", {}, self.COLUMNS) == ()
