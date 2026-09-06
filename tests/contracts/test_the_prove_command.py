"""The exit codes and flags `contract prove` offers, held to what the docs promise.

The library underneath is covered thoroughly; this is the surface a person
actually touches, and it was covered by nothing. Its behaviour was established
by running the command by hand and reading the output -- which is precisely the
kind of evidence this whole package exists to say is not evidence. A hand-check
happens once, on one tree, and leaves nothing behind that fails when someone
changes the dispatch.

The exit codes matter more than usual here. A gate that cannot distinguish
"a promise lost its defence" from "the register no longer describes this
contract" collapses two different jobs for two different people into one red
build, and the second one -- regenerate the register -- looks from the outside
exactly like the first.
"""

from __future__ import annotations

import contextlib
import json

import polars as pl
import pytest
import yaml

from heldtospec.cli.contract import _parse_references, prove_contract_cli
from heldtospec.errors import ExitCode


def write_contract(path, columns, **extra):
    body = {"name": "orders", "version": "1", "schema": {"columns": columns}}
    body.update(extra)
    path.write_text(yaml.safe_dump({"contract": body}, sort_keys=False))
    return path


@pytest.fixture
def parent(tmp_path):
    path = tmp_path / "customers.parquet"
    pl.DataFrame({"id": [1, 2, 3, 4, 5]}).write_parquet(path)
    return str(path)


@pytest.fixture
def defended(tmp_path, parent):
    """A contract whose every promise a check can catch."""
    return write_contract(
        tmp_path / "defended.yaml",
        [
            {"name": "order_id", "type": "Int64", "nullable": False, "unique": True},
            {"name": "customer_id", "type": "Int64", "references": "customers.id"},
        ],
    )


@pytest.fixture
def undefended(tmp_path):
    """The same foreign key, with no parent to check it against."""
    return write_contract(
        tmp_path / "undefended.yaml",
        [
            {"name": "order_id", "type": "Int64", "nullable": False},
            {"name": "customer_id", "type": "Int64", "references": "customers.id"},
        ],
    )


class TestWritingTheRegister:
    def test_a_fully_defended_contract_exits_clean(self, defended, tmp_path, parent):
        register = tmp_path / "soundness.json"

        code = prove_contract_cli(
            defended, register, reference_paths={"customers": parent}
        )

        assert code == ExitCode.SUCCESS
        assert register.exists()

    def test_an_undefended_promise_is_a_finding_not_a_pass(self, undefended, tmp_path):
        """Exit 3, the same code `verify` uses for a threshold breach. A
        promise nothing enforces is a finding about the contract in the same
        way a breach is a finding about the data."""
        code = prove_contract_cli(undefended, tmp_path / "s.json")

        assert code == ExitCode.THRESHOLD_VIOLATION

    def test_the_register_names_the_clause_and_pins_its_digest(
        self, undefended, tmp_path
    ):
        register = tmp_path / "s.json"

        prove_contract_cli(undefended, register)

        clauses = {c["clause"]: c for c in json.loads(register.read_text())["clauses"]}
        entry = clauses["customer_id/references"]
        assert entry["verdict"] == "undefended"
        assert entry["clause_digest"].startswith("sha256:")

    def test_a_missing_contract_is_a_config_error(self, tmp_path):
        """Not a finding about the contract -- there is no contract. Reporting
        exit 3 here would send someone to look for an undefended promise in a
        file that does not exist."""
        code = prove_contract_cli(tmp_path / "absent.yaml", tmp_path / "s.json")

        assert code == ExitCode.CONFIG_ERROR


class TestTheGateSeparatesThreeOutcomes:
    def test_an_unchanged_contract_passes_its_own_register(
        self, defended, tmp_path, parent
    ):
        register = tmp_path / "s.json"
        refs = {"customers": parent}
        prove_contract_cli(defended, register, reference_paths=refs)

        code = prove_contract_cli(defended, register, reference_paths=refs, check=True)

        assert code == ExitCode.SUCCESS

    def test_a_lost_defence_exits_three(self, defended, tmp_path, parent):
        """Recorded with a parent, re-checked without one. That is what a
        defence quietly disappearing looks like."""
        register = tmp_path / "s.json"
        prove_contract_cli(defended, register, reference_paths={"customers": parent})

        code = prove_contract_cli(defended, register, check=True)

        assert code == ExitCode.THRESHOLD_VIOLATION

    def test_a_changed_promise_exits_four_not_zero(self, tmp_path):
        """The recorded verdict is not wrong, it is about a different promise.
        Passing here would let a contract be edited out from under its own
        evidence -- the failure mode the digest exists to prevent."""
        path = write_contract(
            tmp_path / "c.yaml",
            [
                {
                    "name": "amount",
                    "type": "Float64",
                    "nullable": False,
                    "constraints": {"max": 100},
                }
            ],
        )
        register = tmp_path / "s.json"
        prove_contract_cli(path, register)

        write_contract(
            tmp_path / "c.yaml",
            [
                {
                    "name": "amount",
                    "type": "Float64",
                    "nullable": False,
                    "constraints": {"max": 100000},
                }
            ],
        )
        code = prove_contract_cli(path, register, check=True)

        assert code == ExitCode.METRIC_ERROR

    def test_checking_against_a_register_that_does_not_exist_exits_four(
        self, defended, tmp_path
    ):
        """ "I could not look" rather than "something is wrong". Exit 3 here
        would report a defect in a contract nobody has graded yet."""
        code = prove_contract_cli(defended, tmp_path / "absent.json", check=True)

        assert code == ExitCode.METRIC_ERROR

    def test_a_failed_check_does_not_overwrite_the_register(
        self, defended, tmp_path, parent
    ):
        """A gate that rewrites the baseline it just failed against has no
        memory: the second run would pass, and the regression would be gone."""
        register = tmp_path / "s.json"
        prove_contract_cli(defended, register, reference_paths={"customers": parent})
        before = register.read_text()

        prove_contract_cli(defended, register, check=True)

        assert register.read_text() == before


class TestReferenceParsing:
    def test_a_pair_becomes_an_alias_and_a_path(self):
        assert _parse_references(["customers=data/c.parquet"]) == {
            "customers": "data/c.parquet"
        }

    def test_surrounding_space_is_trimmed(self):
        assert _parse_references([" customers = c.parquet "]) == {
            "customers": "c.parquet"
        }

    @pytest.mark.parametrize("bad", ["nonsense", "=path", "alias=", "  =  "])
    def test_a_malformed_pair_is_refused_rather_than_skipped(self, bad):
        """Dropping it would leave the foreign key uncompiled and reported as
        undefended, which reads as a contract defect and sends the user to edit
        the wrong file."""
        with pytest.raises(ValueError, match="ALIAS=PATH"):
            _parse_references([bad])

    def test_a_path_containing_an_equals_sign_survives(self):
        """Only the first separator splits. A query string or an S3 key with an
        `=` in it is a real path, not a malformed pair."""
        assert _parse_references(["c=s3://bucket/dt=2026-09-06/c.parquet"]) == {
            "c": "s3://bucket/dt=2026-09-06/c.parquet"
        }


class TestEveryDatasetGetsItsOwnPath:
    """`SchemaCache` is enabled by default and keyed by path.

    Writing every generated dataset to one filename serves a cached layout for
    a file whose schema has since changed. It surfaces as parquet reader errors
    attributed to whichever check touched the column first -- and read without
    knowing the cause, looks exactly like the checker defects this tool exists
    to find. It cost five false verdicts before the cause was found, so the
    requirement is pinned rather than left to a comment.
    """

    def test_no_two_runs_share_a_filename(self, tmp_path):
        from heldtospec.contracts.mapper import CheckDefinition
        from heldtospec.contracts.prove.grader import _Executor

        executor = _Executor(
            [CheckDefinition(dataset="d", scope="table", metric="row_count")],
            tmp_path / "work",
        )
        frame = pl.DataFrame({"a": [1, 2, 3]})

        for _ in range(3):
            # The run itself needs no registry and is expected to blow up; the
            # file it writes on the way is what is under test.
            with contextlib.suppress(Exception):
                executor.run(frame, "same-label")

        written = sorted(p.name for p in (tmp_path / "work").glob("*.parquet"))
        assert len(written) == len(set(written)) == 3, written
