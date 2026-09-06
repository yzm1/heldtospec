"""The end-to-end statement of a plan/run disagreement.

`tests/unit/test_the_run_computes_the_metrics_the_plan_bound.py` holds the
two implementations of column matching to each other. This runs the whole
pipeline once to say what that disagreement cost a user, in the terms a user
would have seen it: a `column_metrics` rule naming a column whose name
contains a regex metacharacter was accepted by `--validate-config`, bound by
the planner, and then not computed -- the run exited 0 having measured the
column with the default metrics instead.

Names like `price(usd)` are what spreadsheet exports produce. The frame here
carries one of those and one plain column, and the two are given *different*
metrics, so a fallback to the defaults is visible as the wrong metric name
rather than only as a missing row.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
import yaml

import heldtospec
from heldtospec.errors import ExitCode


def _config(tmp_path: Path) -> Path:
    pl.DataFrame({"price(usd)": [1.0, None, 3.0], "plain": [1.0, 2.0, 3.0]}).write_csv(
        tmp_path / "data.csv"
    )

    config = {
        "sources": [
            {
                "name": "s",
                "files": [{"path": str(tmp_path / "data.csv"), "alias": "s"}],
            }
        ],
        "validate": [
            {
                "name": "t",
                "dataset": "s",
                "scope": "each_column",
                "checks": ["column_mean"],
                "column_metrics": [
                    {"cols": ["price(usd)"], "metrics": ["column_null_percentage"]}
                ],
            }
        ],
    }
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config))
    return path


def test_a_rule_naming_a_parenthesised_column_is_the_rule_that_runs(
    tmp_path: Path,
):
    result = heldtospec.validate(str(_config(tmp_path)))

    assert result.exit_code == ExitCode.SUCCESS

    measured = {(row["column"], row["metric"]) for row in result.results.to_dicts()}

    assert ("price(usd)", "column_null_percentage") in measured
    assert ("price(usd)", "column_mean") not in measured


def test_and_the_unmatched_column_still_gets_the_defaults(tmp_path: Path):
    """The complement, so the test above cannot pass by a rule that swallowed
    every column."""
    result = heldtospec.validate(str(_config(tmp_path)))

    measured = {(row["column"], row["metric"]) for row in result.results.to_dicts()}

    assert ("plain", "column_mean") in measured
    assert ("plain", "column_null_percentage") not in measured
