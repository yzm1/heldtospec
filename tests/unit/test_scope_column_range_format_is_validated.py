"""A malformed `column_range` must be refused before the run, not during it.

`column_range: amount` -- one column where two are required -- passed
`--validate-config` with exit 0 and then failed the run with exit 4 and two
tracebacks, the message carrying its Python cause:

    Invalid column_range 'amount'. Error: not enough values to unpack
    (expected 2, got 1)

Exit 4 is METRIC_ERROR, and no metric was at fault. The format is now checked
on the options model, so both paths refuse it identically, at config time, and
say what was expected.

Found by running all 17 registered scopes. The rest behave: six require
options and name the missing fields, `correlation` refuses a slice metric with
"scope 'correlation' yields predictor/target pairs", and `windowed` refuses a
String timestamp with "must be Date or Datetime, got String". Only this one
deferred its complaint to run time.
"""

import subprocess
import sys

import polars as pl
import pytest

CONFIG = """version: "0.2"
sources:
  - name: main
    files:
      - alias: main
        path: {path}
validate:
  - name: t
    dataset: main
    scope: {scope}
    scope_options: {{column_range: {value}}}
    checks: [row_count]
"""

SCOPES = ["column_range", "slice_column_iterative"]


@pytest.fixture
def data(tmp_path):
    pl.DataFrame({"id": range(20), "amount": [1.5] * 20}).write_csv(tmp_path / "d.csv")
    return tmp_path


def _run(directory, scope, value, *flags):
    config = directory / "c.yaml"
    config.write_text(CONFIG.format(path=directory / "d.csv", scope=scope, value=value))
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "--config", str(config), *flags],
        capture_output=True,
        text=True,
        timeout=300,
    )


@pytest.mark.parametrize("scope", SCOPES)
def test_validation_refuses_a_range_naming_one_column(data, scope):
    result = _run(data, scope, "amount", "--validate-config")

    assert result.returncode == 1, result.stdout + result.stderr
    combined = result.stdout + result.stderr
    assert "column_range must name exactly two columns" in combined
    assert "amount" in combined


@pytest.mark.parametrize("scope", SCOPES)
def test_the_run_agrees_and_prints_no_traceback(data, scope):
    result = _run(data, scope, "amount")

    assert result.returncode == 1, result.stdout + result.stderr
    assert "Traceback" not in result.stderr, result.stderr
    assert "not enough values to unpack" not in result.stdout + result.stderr


@pytest.mark.parametrize("scope", SCOPES)
def test_a_well_formed_range_still_works(data, scope):
    """Guard: rejecting every range would satisfy the tests above."""
    assert _run(data, scope, '"id,amount"', "--validate-config").returncode == 0
    assert _run(data, scope, '"id,amount"').returncode == 0


@pytest.mark.parametrize("value", ["amount", '"id,"', '",amount"', '"a,b,c"'])
def test_every_malformed_shape_is_refused(data, value):
    """One name, a missing side, and three names are all wrong the same way."""
    assert _run(data, "column_range", value, "--validate-config").returncode == 1
