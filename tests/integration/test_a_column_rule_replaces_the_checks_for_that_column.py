"""A `column_metrics` rule replaces `checks:` for the columns it matches.

`docs/CONFIG_REFERENCE.md` states it in one clause -- column metrics "run for
every selected column unless a matching `column_metrics` rule replaces the
defaults for that column" -- and nothing held it.

It is the kind of rule worth holding precisely because it is easy to read the
other way. Adding one extra metric for one column reads like an addition, and
it is a replacement: the two metrics that column was being measured by stop
running, quietly, and the report simply has fewer rows. Measured on a
three-column frame:

    checks: [column_max, column_min]                    6 records
    ... plus column_metrics on column `a`               5 records

Column `a` keeps only what the rule names. Nothing warns, and the run passes.

This file pins the rule in the four directions that matter -- the matched
column, the unmatched columns, a regex matching several, and a slice metric,
which is scoped to the whole frame and so is not a column's to replace. If the
design is ever changed to merge instead of replace, these fail and say which
behaviour was chosen.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

CONFIG = """
sources:
  - name: s
    files:
      - alias: a
        path: d.csv
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [column_max, column_min, row_count]
{rules}
outputs:
  - type: json
    path: out.json
"""

RULE = """    column_metrics:
      - cols: ["{pattern}"]
        metrics: [column_mean]
"""


@pytest.fixture
def measure(tmp_path):
    (tmp_path / "d.csv").write_text("a,b,c\n1,2,3\n4,5,6\n")

    def run(pattern: str | None) -> set[tuple[str, str | None]]:
        rules = "" if pattern is None else RULE.format(pattern=pattern)
        (tmp_path / "c.yaml").write_text(CONFIG.format(rules=rules))
        completed = subprocess.run(
            [sys.executable, "-m", "heldtospec", "-c", "c.yaml"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stdout[-2000:]
        payload = json.loads((tmp_path / "out.json").read_text())
        return {(r["metric"], r.get("column")) for r in payload["results"]}

    return run


def test_without_a_rule_every_column_gets_every_check(measure):
    """The premise. Without this the comparisons below prove nothing."""
    measured = measure(None)

    assert {c for m, c in measured if m == "column_max"} == {"a", "b", "c"}
    assert {c for m, c in measured if m == "column_min"} == {"a", "b", "c"}


def test_a_matched_column_keeps_only_what_the_rule_names(measure):
    """The replacement, and the surprise: `a` loses both of its checks."""
    measured = measure("^a$")

    assert ("column_mean", "a") in measured
    assert ("column_max", "a") not in measured, (
        "column `a` still gets the global checks; the documented rule is that "
        "a matching column_metrics rule replaces them"
    )
    assert ("column_min", "a") not in measured


def test_the_other_columns_are_untouched(measure):
    """Replacement is per column, not per task."""
    measured = measure("^a$")

    for column in ("b", "c"):
        assert ("column_max", column) in measured
        assert ("column_min", column) in measured
        assert ("column_mean", column) not in measured


def test_a_regex_replaces_for_every_column_it_matches(measure):
    """`cols` is a list of selectors, so the rule reaches as far as it matches."""
    measured = measure("^[ab]$")

    assert {c for m, c in measured if m == "column_mean"} == {"a", "b"}
    assert {c for m, c in measured if m == "column_max"} == {"c"}


def test_a_slice_metric_is_not_a_column_rule_to_replace(measure):
    """`row_count` is scoped to the frame, so no column rule displaces it.

    Without this, "the rule replaces the checks" could be read as replacing
    the whole `checks:` list, which would silently drop the row count too.
    """
    assert ("row_count", None) in measure(None)
    assert ("row_count", None) in measure("^a$")
    assert ("row_count", None) in measure(".*")


def test_a_rule_matching_everything_replaces_everything(measure):
    """The far end of the same rule, and the shape most likely to surprise:
    one `.*` rule and the entire `checks:` list stops running on any column."""
    measured = measure(".*")

    assert {c for m, c in measured if m == "column_mean"} == {"a", "b", "c"}
    assert not [m for m, _ in measured if m in {"column_max", "column_min"}]
