"""`--validate-config` and `--validate` answer different questions.

`--validate-config` reads no data, so a fault that depends on the data's own
schema is invisible to it. `tests/fixtures/configs/invalid/bad_join.yaml`
names a join column the file does not have, and:

    --validate-config  exit 0
    --validate         exit 1
    a run              exit 1, "Right join column 'nonexistent_column' not found"

The run calls it a Configuration Error, so this is a configuration error that
`--validate-config` cannot see. That is the design -- it is the fast gate on a
config alone -- but "validate syntax and schema only" read as though a pass
meant the config was sound, so docs/CLI.md now says what it cannot catch and
points at the stronger flag.

These tests pin both halves. If `--validate-config` ever starts catching this,
it has begun reading data and its contract has changed; if `--validate` ever
stops, the stronger check has been weakened. Either way the documentation
needs revisiting, and this fails first.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BAD_JOIN = REPO_ROOT / "tests/fixtures/configs/invalid/bad_join.yaml"
GOOD = REPO_ROOT / "tests/fixtures/configs/valid_minimal.yaml"


def _run(config, *flags):
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "--config", str(config), *flags],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=REPO_ROOT,
    )


def test_the_fixtures_this_relies_on_exist():
    """Guard: a missing fixture would make every assertion below vacuous."""
    assert BAD_JOIN.is_file()
    assert GOOD.is_file()


def test_validate_config_cannot_see_a_bad_join_column():
    assert _run(BAD_JOIN, "--validate-config").returncode == 0


@pytest.mark.parametrize("flag", ["--validate", "--dry-run"])
def test_the_stronger_flag_catches_it(flag):
    result = _run(BAD_JOIN, flag)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "nonexistent_column" in result.stdout + result.stderr


def test_the_run_agrees_and_calls_it_a_configuration_error():
    result = _run(BAD_JOIN)

    assert result.returncode == 1
    assert "nonexistent_column" in result.stdout + result.stderr


@pytest.mark.parametrize("flag", ["--validate-config", "--validate"])
def test_a_sound_config_passes_both(flag):
    """Guard: rejecting everything would satisfy the stronger-flag test."""
    assert _run(GOOD, flag).returncode == 0
