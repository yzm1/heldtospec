"""A contract breach is a verification failure, not a heldtospec bug.

`heldtospec contract verify` compares data against a contract. Data that has drifted
away from the contract is the whole point of the command. Three kinds of drift
were classified three different ways:

    values out of the contract's range   ->  exit 3   (violation)
    a column the contract requires gone  ->  exit 5   (UNEXPECTED_ERROR)
    data matching the contract           ->  exit 0

Exit 5 is rendered as "Verification execution failed" and its documented meaning
is "Unexpected internal error" - `docs/CLI.md` invites the user to report it as a
bug. A renamed or dropped column is the most ordinary contract breach there is.

The cause was a blanket `except Exception` around the whole verification. The
missing column raises `ConfigError` out of planning, carrying a genuinely useful
message - "column pattern 'amount' matches no resolved column. Available: ['id',
'total']" - which was then filed under the wrong exit code. The message is kept;
only the classification changed.

Same family as findings 439 (a timeout reported as a config error), 464 (an empty
data file reported as a broken config) and 469: a foreseeable user situation
reported as something else, sending the wrong person to investigate.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
ROWS = 100


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    import polars as pl

    base = tmp_path_factory.mktemp("contract")
    amounts = [float(i % 50) + 1.0 for i in range(ROWS)]

    pl.DataFrame({"id": list(range(1, ROWS + 1)), "amount": amounts}).write_parquet(
        base / "clean.parquet"
    )
    # Within the contract's schema, outside its value range.
    pl.DataFrame(
        {"id": list(range(1, ROWS + 1)), "amount": amounts[:-1] + [999999.0]}
    ).write_parquet(base / "out_of_range.parquet")
    # `amount` renamed: the schema itself no longer matches.
    pl.DataFrame({"id": list(range(1, ROWS + 1)), "total": [1.0] * ROWS}).write_parquet(
        base / "renamed_column.parquet"
    )

    contract = base / "contract.yaml"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "contract",
            "init",
            str(base / "clean.parquet"),
            "-o",
            str(contract),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert contract.exists()
    return base, contract


def _verify(workspace, dataset):
    base, contract = workspace
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "contract",
            "verify",
            str(contract),
            str(base / f"{dataset}.parquet"),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return completed.returncode, completed.stdout + completed.stderr


def test_matching_data_passes(workspace):
    """The premise: a contract generated from this data must accept it, or the
    failures below prove nothing about breach classification."""
    exit_code, output = _verify(workspace, "clean")
    assert exit_code == 0, output[-900:]


def test_out_of_range_values_are_a_violation(workspace):
    """The case that was already right, pinned so it stays the reference."""
    exit_code, _ = _verify(workspace, "out_of_range")
    assert exit_code == 3


def test_a_missing_column_is_a_violation_not_an_internal_error(workspace):
    exit_code, _ = _verify(workspace, "renamed_column")
    assert exit_code == 3, (
        f"a renamed column exited {exit_code}; 5 means heldtospec reported its own "
        "bug for a contract breach"
    )


def test_the_two_breach_kinds_are_classified_alike(workspace):
    """The defect stated as a comparison. Both are 'the data no longer matches
    the contract', and a caller cannot reasonably treat them differently."""
    out_of_range, _ = _verify(workspace, "out_of_range")
    renamed, _ = _verify(workspace, "renamed_column")
    assert out_of_range == renamed, (
        f"out-of-range exited {out_of_range}, renamed column exited {renamed}"
    )


def test_the_diagnostic_detail_survives(workspace):
    """Reclassifying must not cost the message. Naming the missing column and
    listing what was found is the useful part."""
    _, output = _verify(workspace, "renamed_column")
    assert "amount" in output
    assert "total" in output


def test_the_failure_reads_as_a_contract_failure(workspace):
    """ "Verification execution failed" describes the tool; "Data does not match
    contract" describes the data. Only one of those is true here."""
    _, output = _verify(workspace, "renamed_column")
    assert "does not match contract" in output
    assert "Verification execution failed" not in output


class TestAMissingFileIsNotAnInternalError:
    """`contract lint` and `contract docs` exited 5 for a file that is not there.

    The panel read

        ✗ Unexpected error:
        Contract file not found: missing.yaml

    - the message already knew exactly what had happened, and the command still
    reported it under the code `docs/CLI.md` documents as "Unexpected internal
    error", which invites a bug report.

    Every other path in heldtospec treats an absent file as the user's problem: the
    main run exits 1 for a missing config, and all six data loaders exit 2 for a
    missing data file (finding 464). Found while waiting for a test run, by
    asking the *other* contract subcommands the same question that produced
    finding 474.
    """

    #: Every subcommand that takes a contract path.
    SUBCOMMANDS = ["lint", "docs", "verify"]

    def _missing(self, workspace, subcommand):
        base, _ = workspace
        absent = base / "not_here.yaml"
        assert not absent.exists()
        argv = [sys.executable, "-m", "heldtospec", "contract", subcommand, str(absent)]
        if subcommand == "verify":
            argv.append(str(base / "clean.parquet"))
        if subcommand == "docs":
            argv += ["-o", str(base / "out.md")]
        completed = subprocess.run(
            argv, cwd=REPO_ROOT, capture_output=True, text=True, timeout=200
        )
        return completed.returncode, completed.stdout + completed.stderr

    @pytest.mark.parametrize("subcommand", SUBCOMMANDS)
    def test_a_missing_contract_is_not_an_internal_error(self, subcommand, workspace):
        exit_code, _ = self._missing(workspace, subcommand)
        assert exit_code != 5, (
            f"contract {subcommand} reported a missing file as an internal error"
        )

    @pytest.mark.parametrize("subcommand", SUBCOMMANDS)
    def test_the_panel_does_not_call_it_unexpected(self, subcommand, workspace):
        """The exit code and the words have to agree. "Unexpected error" above a
        message saying the file was not found is the tool contradicting
        itself."""
        _, output = self._missing(workspace, subcommand)
        assert "Unexpected error" not in output, output[-500:]

    def test_all_the_subcommands_agree(self, workspace):
        """The defect as a comparison: one missing file, one answer."""
        codes = {
            subcommand: self._missing(workspace, subcommand)[0]
            for subcommand in self.SUBCOMMANDS
        }
        assert len(set(codes.values())) == 1, codes

    @pytest.mark.parametrize("subcommand", ["lint", "docs"])
    def test_a_malformed_contract_is_still_a_config_error(self, subcommand, workspace):
        """Over-correction guard: a file that exists but is not a contract must
        keep failing, and for its own reason."""
        base, _ = workspace
        broken = base / "not_a_contract.yaml"
        broken.write_text("not: a contract\n", encoding="utf-8")
        argv = [sys.executable, "-m", "heldtospec", "contract", subcommand, str(broken)]
        if subcommand == "docs":
            argv += ["-o", str(base / "out2.md")]
        completed = subprocess.run(
            argv, cwd=REPO_ROOT, capture_output=True, text=True, timeout=200
        )
        assert completed.returncode == 1
