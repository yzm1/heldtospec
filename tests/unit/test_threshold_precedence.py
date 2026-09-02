"""Which threshold applies to a given (column, metric) pair.

The precedence between `thresholds` and `column_thresholds` was not written
down anywhere, and it takes four experiments to work out from the outside: does
a column-specific rule replace the task-level one for that column, or add to
it? Does overriding one metric for a column drop that column's other rules?

The answers are the sensible ones -- most specific wins, per (column, metric)
pair, and nothing else is dropped -- which is exactly why they are worth
pinning. Behaviour a reader has to infer is behaviour that can change without
anyone noticing it has, and CONFIG_REFERENCE now states these rules, so this
file is what keeps that statement true.
"""

from __future__ import annotations

import textwrap

import pytest

import heldtospec
from heldtospec.errors import ExitCode


@pytest.fixture
def data(tmp_path):
    path = tmp_path / "d.csv"
    path.write_text("a,b\n1,10\n2,20\n3,30\n")
    return path


def _run(tmp_path, data, threshold_block: str):
    config = tmp_path / "c.yaml"
    config.write_text(
        f"sources: [{{name: s, files: [{{alias: m, path: {data}}}]}}]\n"
        "validate:\n"
        "  - name: t\n"
        "    dataset: s\n"
        "    scope: each_column\n"
        "    checks: [column_mean, column_max]\n" + textwrap.indent(threshold_block, "")
    )
    return heldtospec.validate(str(config))


TASK_LEVEL_ONLY = """    thresholds:
      column_mean: {min: 100}
"""

COLUMN_LEVEL_ONLY = """    column_thresholds:
      a:
        column_mean: {min: 1}
"""

BOTH = """    thresholds:
      column_mean: {min: 100}
    column_thresholds:
      a:
        column_mean: {min: 1}
"""

ONE_METRIC_OVERRIDDEN = """    thresholds:
      column_mean: {min: 100}
      column_max: {min: 100}
    column_thresholds:
      a:
        column_mean: {min: 1}
"""


def test_a_task_level_threshold_applies_to_every_column(tmp_path, data):
    result = _run(tmp_path, data, TASK_LEVEL_ONLY)
    assert result.exit_code == ExitCode.THRESHOLD_VIOLATION
    assert {v["column"] for v in result.violations} == {"a", "b"}


def test_a_column_threshold_gates_only_that_column(tmp_path, data):
    """`b` has no rule at all, so it is measured and gates nothing."""
    result = _run(tmp_path, data, COLUMN_LEVEL_ONLY)
    assert result.exit_code == ExitCode.SUCCESS
    assert result.violations == []


def test_the_column_rule_wins_and_the_others_fall_back(tmp_path, data):
    """`a` uses its own bound and passes; `b` falls back to task level."""
    result = _run(tmp_path, data, BOTH)
    assert result.exit_code == ExitCode.THRESHOLD_VIOLATION
    assert {v["column"] for v in result.violations} == {"b"}


def test_overriding_one_metric_keeps_the_column_s_other_rules(tmp_path, data):
    """The trap this checks for: mentioning a column must not exempt it.

    `a` overrides only `column_mean`, so its `column_max` is still gated by the
    task-level rule. Were the override per-column rather than per-metric, `a`
    would silently stop being checked for `column_max`.
    """
    result = _run(tmp_path, data, ONE_METRIC_OVERRIDDEN)
    breached = {(v["column"], v["metric"]) for v in result.violations}

    assert ("a", "column_max") in breached, breached
    assert ("a", "column_mean") not in breached, breached
    assert ("b", "column_mean") in breached, breached
    assert ("b", "column_max") in breached, breached


def test_a_metric_with_no_threshold_anywhere_gates_nothing(tmp_path, data):
    result = _run(tmp_path, data, "")
    assert result.exit_code == ExitCode.SUCCESS
    assert len(result.results) == 4, "both metrics should still be measured"
