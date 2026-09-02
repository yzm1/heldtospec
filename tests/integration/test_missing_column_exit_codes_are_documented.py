"""A dropped column exits 3 through `contract verify` and 1 through a run.

Both are defensible. A contract states what the data should contain, so a
missing column breaches it; a config is an instruction set, and a name
matching nothing is as likely to be a typo as drift. The tool cannot tell
them apart, so it answers according to which command was asked.

What made this worth pinning is that the split is invisible from the exit-code
table alone, and it bites hardest for a config produced by `heldtospec infer` --
which describes data exactly as a contract does, but is run as a config. Schema
drift there exits 1, not 3, so a CI job branching on 3 to mean "the data moved"
misses it.

These tests hold both halves in place. If either is ever changed to agree with
the other, this fails and `docs/CLI.md` needs updating with it.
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
    scope: columns
    columns:
      cat:
        - name: column_null_percentage
    thresholds:
      column_null_percentage: {{max: 100.0}}
"""


@pytest.fixture
def data(tmp_path):
    full = pl.DataFrame({"id": [1, 2, 3], "cat": ["a", "b", "c"]})
    full.write_csv(tmp_path / "full.csv")
    full.write_parquet(tmp_path / "full.parquet")
    dropped = full.drop("cat")
    dropped.write_csv(tmp_path / "dropped.csv")
    dropped.write_parquet(tmp_path / "dropped.parquet")
    return tmp_path


def _heldtospec(*args, **kwargs):
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", *args],
        capture_output=True,
        text=True,
        timeout=300,
        **kwargs,
    )


def test_a_run_calls_a_missing_column_a_config_error(data):
    config = data / "c.yaml"
    config.write_text(CONFIG.format(path=data / "dropped.csv"))

    result = _heldtospec("--config", str(config))

    assert result.returncode == 1, result.stdout + result.stderr
    assert "matches no resolved column" in result.stdout + result.stderr


def test_the_same_config_passes_when_the_column_is_there(data):
    """Guard: exiting 1 for every input would satisfy the test above."""
    config = data / "c.yaml"
    config.write_text(CONFIG.format(path=data / "full.csv"))

    assert _heldtospec("--config", str(config)).returncode == 0


def test_contract_verify_calls_the_same_loss_a_violation(data):
    contract = data / "contract.yaml"
    assert (
        _heldtospec(
            "contract", "init", str(data / "full.parquet"), "-o", str(contract)
        ).returncode
        == 0
    )

    intact = _heldtospec(
        "contract", "verify", str(contract), str(data / "full.parquet")
    )
    breached = _heldtospec(
        "contract", "verify", str(contract), str(data / "dropped.parquet")
    )

    assert intact.returncode == 0, intact.stdout + intact.stderr
    assert breached.returncode == 3, breached.stdout + breached.stderr


def test_the_two_paths_still_disagree(data):
    """The point of the documentation note: same loss, two codes."""
    config = data / "c.yaml"
    config.write_text(CONFIG.format(path=data / "dropped.csv"))
    contract = data / "contract.yaml"
    _heldtospec("contract", "init", str(data / "full.parquet"), "-o", str(contract))

    run = _heldtospec("--config", str(config)).returncode
    verify = _heldtospec(
        "contract", "verify", str(contract), str(data / "dropped.parquet")
    ).returncode

    assert (run, verify) == (1, 3), (
        f"the split changed: run={run} verify={verify}. docs/CLI.md documents "
        f"1 and 3 respectively and needs updating with this."
    )
