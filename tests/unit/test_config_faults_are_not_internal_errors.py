"""A wrong `rename:` or `row_filter:` is the user's mistake, not a crash.

Both reached the CLI's top-level handler, which reports "Unexpected critical
error", prints a traceback, and exits 5 - the code reserved for Lydite itself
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
        [sys.executable, "-m", "lydite", "-c", "c.yaml"],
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
        f"5 means Lydite reported its own failure for a config fault"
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
