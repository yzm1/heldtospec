"""A wrong `rename:` or `row_filter:` is the user's mistake, not a crash.

Both reached the CLI's top-level handler, which reports "Unexpected critical
error", prints a traceback, and exits 5 - the code reserved for HeldToSpec itself
going wrong. To a CI system that is the difference between "your config is
wrong" and "this tool is broken".

Polars' own messages name neither the alias nor the setting they came from:

    "no_such_col" not found
    unable to parse 'this is not sql (((' as Expr

so the wrapping adds what makes them actionable - which alias, which file, and
for a rename, the columns that do exist. That is the same treatment `cols:`
already had.
"""

import subprocess
import sys
from pathlib import Path

import polars as pl
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

CONFIG = """version: '0.2'
sources:
  - name: m
    files: [{{alias: m, path: d.csv{extra}}}]
validate: [{{name: t, dataset: m, scope: table, checks: [row_count]}}]
"""


def _run(tmp_path, extra: str):
    pl.DataFrame({"a": [1, 2], "b": [3, 4]}).write_csv(tmp_path / "d.csv")
    (tmp_path / "c.yaml").write_text(CONFIG.format(extra=extra))
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", "c.yaml"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )


FAULTS = {
    "rename": ", rename: {no_such_col: x}",
    "row_filter": ", row_filter: 'this is not sql ((('",
}


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_it_is_reported_as_a_data_error_not_an_internal_one(fault, tmp_path):
    completed = _run(tmp_path, FAULTS[fault])
    assert completed.returncode == 2, (
        f"expected DATA_ERROR (2), got {completed.returncode}; "
        f"5 means HeldToSpec reported its own failure for a config fault"
    )


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_no_traceback_reaches_the_user(fault, tmp_path):
    combined = _both(_run(tmp_path, FAULTS[fault]))
    assert "Traceback (most recent call last)" not in combined
    assert "Unexpected critical error" not in combined


def test_the_rename_error_names_what_exists(tmp_path):
    """Without the available columns the user cannot act on it."""
    combined = _both(_run(tmp_path, FAULTS["rename"]))
    assert "no_such_col" in combined
    assert "Available: a, b" in combined
    assert "'m'" in combined, "the alias is what identifies the source at fault"


def test_the_filter_error_quotes_the_expression(tmp_path):
    combined = _both(_run(tmp_path, FAULTS["row_filter"]))
    assert "this is not sql" in combined
    assert "row_filter" in combined


def test_a_valid_rename_and_filter_still_run(tmp_path):
    """Guard: the checks must not reject correct configs.

    The filter names the *renamed* column, which is the documented order -
    rename first, then filter - so this also pins that.
    """
    completed = _run(tmp_path, ", rename: {a: renamed_a}, row_filter: 'renamed_a > 1'")
    assert completed.returncode == 0, _both(completed)[-800:]


def _both(completed) -> str:
    return completed.stdout + completed.stderr


#: A spread of ways a config can be wrong, each exercising a different part of
#: the pipeline: a scope's options, a metric's parameters, a column that is not
#: there, an expression that will not parse.
FAULT_BATTERY = {
    "unknown_scope": "scope: no_such_scope\n    checks: [row_count]",
    "unknown_metric": "scope: table\n    checks: [no_such_metric]",
    "bad_scope_option": (
        "scope: per_group\n"
        "    scope_options: {group_by: [no_such_col]}\n"
        "    checks: [row_count]"
    ),
    "bad_metric_param": (
        "scope: each_column\n"
        "    column_metrics: [{cols: [t], metrics: "
        "[{name: regex_match, parameters: {pattern: 5}}]}]"
    ),
    # `checks:` applies to whatever columns are selected, so it cannot name a
    # missing one - only an explicit `cols:` can. The first version of this
    # entry used `checks:` and exited 0, which the "battery actually fails"
    # guard caught.
    "column_not_selected": (
        "scope: each_column\n    column_metrics: [{cols: [t], metrics: [column_mean]}]"
    ),
}

BATTERY_CONFIG = """version: '0.2'
sources:
  - name: m
    files: [{{alias: m, path: d.csv, cols: [a]}}]
validate:
  - name: t
    dataset: m
    {task}
"""


def _run_battery(tmp_path, task: str):
    pl.DataFrame({"a": [1, 2, 3], "t": ["x", "y", "z"]}).write_csv(tmp_path / "d.csv")
    (tmp_path / "c.yaml").write_text(BATTERY_CONFIG.format(task=task))
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", "c.yaml"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("fault", sorted(FAULT_BATTERY))
def test_a_config_fault_never_reports_an_internal_error(fault, tmp_path):
    """Exit 5 means HeldToSpec failed. A wrong config is not that.

    Two paths used to land here - a bad `rename:` and a bad `row_filter:` -
    and the code a CI system sees is the difference between "your config is
    wrong" and "this tool is broken".
    """
    completed = _run_battery(tmp_path, FAULT_BATTERY[fault])
    assert completed.returncode != 5, (
        f"{fault} produced UNEXPECTED_ERROR:\n{_both(completed)[-900:]}"
    )


@pytest.mark.parametrize("fault", sorted(FAULT_BATTERY))
def test_the_battery_actually_fails(fault, tmp_path):
    """Guard: without this, the assertion above passes on configs that work."""
    assert _run_battery(tmp_path, FAULT_BATTERY[fault]).returncode != 0


@pytest.mark.parametrize("fault", sorted(FAULT_BATTERY))
def test_a_config_fault_prints_no_traceback(fault, tmp_path):
    combined = _both(_run_battery(tmp_path, FAULT_BATTERY[fault]))
    assert "Traceback (most recent call last)" not in combined, combined[-900:]
