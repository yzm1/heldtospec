"""A threshold violation on a table-scoped metric must not say `on None`.

The log line read:

    Threshold violation: row_count on None: 2.0 min 1000.0

`row_count` is table-scoped and has no column, so `v.column` is None and the
f-string interpolated it. In a CI log, where this line is the whole report,
`on None` reads as a defect in HeldToSpec rather than a fact about the data.

The three other renderers of a violation already handled it -- `results.py`
substitutes "table", `cli/errors.py` guards it in two places. The log line,
the one an operator is most likely to be reading, was the one that did not.
"""

from __future__ import annotations

import logging

import polars as pl
import pytest

import heldtospec


@pytest.fixture
def data(tmp_path):
    path = tmp_path / "d.csv"
    pl.DataFrame({"a": [1, 2], "b": [None, 3]}).write_csv(path)
    return path


def _config(tmp_path, data, scope: str, checks: str, thresholds: str) -> str:
    path = tmp_path / f"{scope}.yaml"
    path.write_text(
        f"""
sources:
  - name: s
    files:
      - alias: main
        path: {data}
validate:
  - name: t
    dataset: s
    scope: {scope}
    checks: [{checks}]
    thresholds:
{thresholds}
"""
    )
    return str(path)


def _violation_lines(caplog) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if "Threshold violation" in record.getMessage()
    ]


def test_a_table_scoped_violation_names_no_column(tmp_path, data, caplog):
    config = _config(
        tmp_path, data, "table", "row_count", "      row_count:\n        min: 1000"
    )
    with caplog.at_level(logging.ERROR, logger="heldtospec.evaluator"):
        result = heldtospec.validate(config)

    assert not result.passed
    lines = _violation_lines(caplog)
    assert lines, "no violation was logged; the test proves nothing"
    assert not any("None" in line for line in lines), lines
    assert any(line.startswith("Threshold violation: row_count:") for line in lines), (
        lines
    )


def test_a_column_scoped_violation_still_names_its_column(tmp_path, data, caplog):
    """The clause must disappear only where there is nothing to put in it."""
    config = _config(
        tmp_path,
        data,
        "each_column",
        "column_null_percentage",
        "      column_null_percentage:\n        max: 0.0",
    )
    with caplog.at_level(logging.ERROR, logger="heldtospec.evaluator"):
        result = heldtospec.validate(config)

    assert not result.passed
    lines = _violation_lines(caplog)
    assert lines, "no violation was logged; the test proves nothing"
    assert any(" on b:" in line for line in lines), lines


def test_the_value_and_threshold_survive_the_change(tmp_path, data, caplog):
    """The numbers are the point of the line; dropping the column must not
    disturb them."""
    config = _config(
        tmp_path, data, "table", "row_count", "      row_count:\n        min: 1000"
    )
    with caplog.at_level(logging.ERROR, logger="heldtospec.evaluator"):
        heldtospec.validate(config)

    lines = _violation_lines(caplog)
    assert any("2.0 min 1000.0" in line for line in lines), lines
