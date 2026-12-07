"""Regex expectations must migrate, not be reported unsupported.

`heldtospec migrate gx` listed `expect_column_values_to_match_regex` among the
expectations it could not translate, while `regex_match` sat in the registry
doing exactly that -- "Check percentage of values matching regex pattern",
taking a `pattern` and reporting a percentage.

Regex validation of emails, identifiers and phone numbers is among the
commonest things a GX suite asserts. A migration that dropped it understated
its own success rate and left the user to rewrite by hand what the tool could
already express: on a six-expectation suite the reported rate went from 50% to
66.7% by adding this and its negation.

The mapping is only worth having if it means the same thing as the
expectation, so each case here is checked by running the generated config
against data, not by reading the YAML.
"""

from __future__ import annotations

import json
import subprocess
import sys

from heldtospec.errors import ExitCode
from tests.conftest import isolated_env

VALID = "id,email\n1,x@y.z\n2,p@q.r\n"
HALF_VALID = "id,email\n1,x@y.z\n2,not-an-email\n"


def _suite(tmp_path, expectation_type: str, kwargs: dict) -> str:
    path = tmp_path / "suite.json"
    path.write_text(
        json.dumps(
            {
                "expectation_suite_name": "s",
                "expectations": [
                    {"expectation_type": expectation_type, "kwargs": kwargs}
                ],
            }
        )
    )
    return str(path)


def _migrate(tmp_path, suite: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "migrate", "gx", suite, "-o", "out.yaml"],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=300,
    )


def _run_migrated(tmp_path, csv: str) -> int:
    (tmp_path / "d.csv").write_text(csv)
    generated = (tmp_path / "out.yaml").read_text()
    (tmp_path / "run.yaml").write_text(
        generated.replace("REPLACE_WITH_DATA_PATH", "d.csv")
    )
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", "run.yaml"],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=300,
    ).returncode


def test_a_regex_expectation_is_no_longer_unsupported(tmp_path):
    suite = _suite(
        tmp_path,
        "expect_column_values_to_match_regex",
        {"column": "email", "regex": "^.+@.+$"},
    )
    completed = _migrate(tmp_path, suite)

    assert completed.returncode == 0, completed.stderr
    assert "expect_column_values_to_match_regex" not in completed.stdout, (
        "still listed as unsupported:\n" + completed.stdout
    )
    assert "regex_match" in (tmp_path / "out.yaml").read_text()


def test_the_migrated_check_passes_data_the_expectation_would(tmp_path):
    _migrate(
        tmp_path,
        _suite(
            tmp_path,
            "expect_column_values_to_match_regex",
            {"column": "email", "regex": "^.+@.+$"},
        ),
    )
    assert _run_migrated(tmp_path, VALID) == ExitCode.SUCCESS


def test_the_migrated_check_fails_data_the_expectation_would(tmp_path):
    """GX with no `mostly` requires every value to match."""
    _migrate(
        tmp_path,
        _suite(
            tmp_path,
            "expect_column_values_to_match_regex",
            {"column": "email", "regex": "^.+@.+$"},
        ),
    )
    assert _run_migrated(tmp_path, HALF_VALID) == ExitCode.THRESHOLD_VIOLATION


def test_mostly_becomes_the_minimum_percentage(tmp_path):
    """`mostly: 0.5` allows half the rows to fail, so half-valid data passes."""
    _migrate(
        tmp_path,
        _suite(
            tmp_path,
            "expect_column_values_to_match_regex",
            {"column": "email", "regex": "^.+@.+$", "mostly": 0.5},
        ),
    )
    assert "min: 50.0" in (tmp_path / "out.yaml").read_text()
    assert _run_migrated(tmp_path, HALF_VALID) == ExitCode.SUCCESS


def test_the_negation_maps_to_a_maximum(tmp_path):
    """`not_match` is the same metric bounded from above, so a suite mixing
    both directions produces two checks of one shape."""
    _migrate(
        tmp_path,
        _suite(
            tmp_path,
            "expect_column_values_to_not_match_regex",
            {"column": "email", "regex": "^BAD"},
        ),
    )
    assert "max: 0.0" in (tmp_path / "out.yaml").read_text()
    assert _run_migrated(tmp_path, VALID) == ExitCode.SUCCESS
    assert (
        _run_migrated(tmp_path, "id,email\n1,BADvalue\n2,p@q.r\n")
        == ExitCode.THRESHOLD_VIOLATION
    )


def test_the_reported_success_rate_reflects_the_new_mappings(tmp_path):
    """The number a migrating user reads to decide how much is left to do."""
    path = tmp_path / "mixed.json"
    path.write_text(
        json.dumps(
            {
                "expectation_suite_name": "s",
                "expectations": [
                    {
                        "expectation_type": "expect_column_values_to_not_be_null",
                        "kwargs": {"column": "id"},
                    },
                    {
                        "expectation_type": "expect_column_values_to_match_regex",
                        "kwargs": {"column": "email", "regex": "^.+@.+$"},
                    },
                ],
            }
        )
    )
    completed = _migrate(tmp_path, str(path))
    assert "100.0%" in completed.stdout, completed.stdout
