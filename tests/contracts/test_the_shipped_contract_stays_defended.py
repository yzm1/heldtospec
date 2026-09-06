"""The ratchet, installed where it actually fires.

A checker that does not run is the defect this whole package is named after.
`contract prove --check` was written as a CI gate, and CI here does not run --
GitHub Actions bills per commit and this repository has not opened yet, so a
step added to a workflow would be a promise recorded in a file nobody executes.
The `.github` step exists for the day it turns on. This is what fires today.

The subject is `examples/contracts/orders.yaml`, which carries one clause of
every mechanical kind, and the baseline is the register committed beside it. So
this is a regression test on the compiler expressed as evidence rather than as
assertions: if `contract_to_checks` stops emitting a check for a promise, the
recorded `sound` becomes `undefended` and the gate fails with the clause named.
Nothing here restates what the compiler should do -- the register records what
it *did*, on a tree where it was verified, and the test holds it to that.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from heldtospec.cli.contract import prove_contract_cli
from heldtospec.errors import ExitCode
from heldtospec.metric_loader import discover_and_load_all_metrics

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACT = REPO_ROOT / "examples/contracts/orders.yaml"
REGISTER = REPO_ROOT / "examples/contracts/orders.soundness.json"
PARENT = REPO_ROOT / "examples/contracts/customers.csv"


@pytest.fixture(scope="module", autouse=True)
def _metrics():
    discover_and_load_all_metrics()


@pytest.fixture(scope="module")
def committed() -> dict:
    return json.loads(REGISTER.read_text())


class TestTheRegisterIsPresentAndMeansSomething:
    def test_the_worked_contract_and_its_register_are_both_shipped(self):
        """A register with no contract is unfalsifiable, and a contract with no
        register is the state this repository was in while shipping the tool
        that produces them."""
        assert CONTRACT.exists() and REGISTER.exists() and PARENT.exists()

    def test_the_contract_exercises_every_mechanical_kind(self, committed):
        """A baseline over three easy clauses would pass forever. The subject
        has to be wide enough that losing a defence shows up here."""
        from heldtospec.contracts.clauses import MECHANICAL_KINDS

        graded = {entry["kind"] for entry in committed["clauses"]}

        missing = {kind.value for kind in MECHANICAL_KINDS} - graded
        assert missing == set(), sorted(missing)

    def test_nothing_in_the_baseline_is_an_unexplained_finding(self, committed):
        """The register is shipped as an example as well as a baseline. A
        `vacuous` or `undefended` clause sitting in it, unaccompanied by an
        `accepted` reason, would be teaching the shape it warns about."""
        assert committed["summary"]["actionable"] == 0, [
            entry["clause"]
            for entry in committed["clauses"]
            if entry["verdict"] not in {"sound", "accepted", "ungradeable"}
        ]

    def test_the_ungraded_clauses_say_why(self, committed):
        """`ungradeable` is honest only while it carries a reason. Without one
        it is indistinguishable from a clause nobody looked at."""
        for entry in committed["clauses"]:
            if entry["verdict"] == "ungradeable":
                assert len(entry["detail"]) > 30, entry


class TestTheGateHoldsTheBaseline:
    def test_the_shipped_contract_still_grades_as_recorded(self, tmp_path):
        """The ratchet. Exit 0 means every promise is defended or accounted for
        exactly as the committed register says; exit 3 means one lost its
        defence; exit 4 means the register no longer describes the contract and
        needs regenerating.

        Run against a copy of the register so a failure cannot rewrite the
        baseline it just failed -- a gate that overwrites its own evidence
        passes on the second run and forgets what it found on the first.
        """
        scratch = tmp_path / "orders.soundness.json"
        scratch.write_text(REGISTER.read_text())

        code = prove_contract_cli(
            CONTRACT,
            scratch,
            reference_paths={"customers": str(PARENT)},
            check=True,
        )

        assert code == ExitCode.SUCCESS, (
            "the shipped contract no longer grades as its register records. "
            "If the change is intended, regenerate with: heldtospec contract "
            "prove examples/contracts/orders.yaml --register "
            "examples/contracts/orders.soundness.json --reference "
            "customers=examples/contracts/customers.csv"
        )
        assert scratch.read_text() == REGISTER.read_text()

    def test_the_gate_notices_a_defence_going_missing(self, tmp_path):
        """Teeth. Drop the parent table and the foreign key becomes
        undefended, which is precisely the shape of a promise quietly losing
        its check."""
        scratch = tmp_path / "orders.soundness.json"
        scratch.write_text(REGISTER.read_text())

        code = prove_contract_cli(CONTRACT, scratch, check=True)

        assert code != ExitCode.SUCCESS
