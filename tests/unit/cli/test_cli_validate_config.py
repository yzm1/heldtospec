"""`--validate-config` must actually validate the config.

It used to print a green tick and exit 0 having checked nothing beyond the
Pydantic parse that already happened at load time, so a config naming a metric
that does not exist was reported as valid:

    ✓ Config syntax and schema validated successfully
      Data sources: 1
      Analysis tasks: 1
    exit code: 0

Meanwhile `validator.validate_config`, which does check these things, was dead
code that no production caller invoked.

Run as subprocesses on purpose: the contract under test is the process exit
code, and in-process invocation with a mocked parser would not exercise it.
"""

import subprocess
import sys

import pytest

VALID = """
sources:
  - name: d
    files:
      - alias: main
        path: {csv}
validate:
  - name: t
    dataset: d
    scope: each_column
    checks:
      - row_count
"""

UNKNOWN_METRIC = VALID.replace("      - row_count", "      - no_such_metric_at_all")

UNKNOWN_DATASET = VALID.replace("    dataset: d", "    dataset: not_defined_anywhere")

BAD_PARAMS = """
sources:
  - name: d
    files:
      - alias: main
        path: {csv}
validate:
  - name: t
    dataset: d
    scope: each_column
    checks:
      - name: regex_match
        parameters:
          pattern: "^x$"
          bogus_param: 1
"""


@pytest.fixture
def write_config(tmp_path):
    csv = tmp_path / "d.csv"
    csv.write_text("a,b\n1,2\n", encoding="utf-8")

    def _write(template: str):
        path = tmp_path / "c.yaml"
        path.write_text(template.format(csv=csv), encoding="utf-8")
        return path

    return _write


def run_validate_config(config_path):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec.cli.main",
            "-c",
            str(config_path),
            "--validate-config",
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_valid_config_passes(write_config):
    """The risk of this change is rejecting configs that are actually fine."""
    result = run_validate_config(write_config(VALID))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "validated successfully" in result.stdout


def test_unknown_metric_is_rejected(write_config):
    result = run_validate_config(write_config(UNKNOWN_METRIC))
    assert result.returncode != 0, "a config naming a nonexistent metric exited 0"
    assert "no_such_metric_at_all" in result.stdout


def test_unknown_dataset_reference_is_rejected(write_config):
    result = run_validate_config(write_config(UNKNOWN_DATASET))
    assert result.returncode != 0
    assert "not_defined_anywhere" in result.stdout


def test_unknown_metric_parameter_is_rejected(write_config):
    result = run_validate_config(write_config(BAD_PARAMS))
    assert result.returncode != 0
    assert "bogus_param" in result.stdout


def test_missing_data_file_is_not_checked_here(tmp_path):
    """The no-data contract is deliberate, and the output has to say so.

    Reading files is what --validate and --plan are for. This asserts the
    boundary explicitly so nobody later reads the passing exit code as a
    promise that the data is loadable.
    """
    path = tmp_path / "c.yaml"
    path.write_text(
        VALID.format(csv="/nonexistent/definitely/not/here.csv"), encoding="utf-8"
    )
    result = run_validate_config(path)
    assert result.returncode == 0
    assert "Data files were not read" in result.stdout
    assert "use --validate to check them" in result.stdout
    assert "--validate-only" not in result.stdout
