"""What the check set is worth, established by running it against a broken copy.

A passing check tells you the data was fine. It does not tell you the check
would have noticed had the data been wrong, and those are different facts: a
`value_range` whose bounds were typed as placeholders passes forever and catches
nothing. The only way to tell them apart is to break the promise on purpose and
watch.

So each test here grades a contract whose answer is known in advance, and
asserts the verdict rather than the exit code. The interesting cases are the
ones where the grader must *refuse*: a mutation that broke more than it meant
to, a check that never ran because an earlier one crashed, a baseline that was
already failing. In every one of those the honest answer is "nobody looked",
and reporting them `vacuous` instead would accuse a working check of being
decorative -- the one mistake this tool cannot afford to make, because it is
the mistake that gets it uninstalled.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.contracts.models import (
    ColumnConstraint,
    ColumnDefinition,
    CompletenessSLA,
    ContractCheck,
    ContractDefinition,
    QualitySLA,
    SchemaDefinition,
    SLADefinition,
)
from heldtospec.contracts.prove import Verdict, prove_contract
from heldtospec.metric_loader import discover_and_load_all_metrics


@pytest.fixture(scope="module", autouse=True)
def _metrics():
    # The registry is empty until something fills it, and an unregistered
    # metric fails the run as a config error -- which would look from here
    # exactly like a contract whose checks do not work.
    discover_and_load_all_metrics()


def contract(columns, **kwargs) -> ContractDefinition:
    kwargs.setdefault("name", "orders")
    kwargs.setdefault("version", "1")
    return ContractDefinition(schema=SchemaDefinition(columns=columns), **kwargs)


@pytest.fixture(scope="module")
def parent(tmp_path_factory) -> str:
    path = tmp_path_factory.mktemp("parents") / "customers.parquet"
    pl.DataFrame({"id": [1, 2, 3, 4, 5]}).write_parquet(path)
    return str(path)


@pytest.fixture(scope="module")
def well_defended(tmp_path_factory, parent):
    """A contract where every mechanical promise has a working check.

    Graded once and asserted over many times: each grade runs the full check
    set against one dataset per clause, so doing it per-test would spend
    minutes proving the same thing.
    """
    subject = contract(
        [
            ColumnDefinition(
                name="order_id", type="Int64", nullable=False, unique=True
            ),
            ColumnDefinition(
                name="status",
                type="String",
                nullable=False,
                allowed_values=["open", "closed"],
            ),
            ColumnDefinition(
                name="amount",
                type="Float64",
                nullable=False,
                constraints=ColumnConstraint(min=0, max=100),
            ),
            ColumnDefinition(
                name="code",
                type="String",
                nullable=False,
                constraints=ColumnConstraint(regex=r"^[A-Z]{3}$"),
            ),
            ColumnDefinition(
                name="customer_id",
                type="Int64",
                nullable=False,
                references="customers.id",
            ),
        ],
        sla=SLADefinition(completeness=CompletenessSLA(min_rows=10)),
    )
    return prove_contract(
        subject,
        tmp_path_factory.mktemp("prove"),
        reference_paths={"customers": parent},
    )


def verdict_for(result, clause: str) -> str:
    return next(v.verdict for v in result.verdicts if v.clause == clause)


class TestTheWitnessComesFirst:
    def test_conforming_data_passes_every_check(self, well_defended):
        """If it did not, no verdict below it would describe a clause -- it
        would describe the generator."""
        assert not well_defended.baseline_failed

    def test_an_over_constrained_check_is_named_and_grading_stops(
        self, tmp_path, parent
    ):
        """A range whose floor is above its ceiling rejects every row,
        including conforming ones. The clause that rejects its own witness is
        reported; the rest are `unassessed` rather than assumed fine, because a
        verdict read against a failing baseline is about the baseline."""
        subject = contract(
            [
                ColumnDefinition(name="a", type="Int64", nullable=False),
                ColumnDefinition(
                    name="b",
                    type="Int64",
                    constraints=[ColumnConstraint(min=10), ColumnConstraint(max=5)],
                ),
            ]
        )

        result = prove_contract(subject, tmp_path)

        assert result.baseline_failed
        assert {v.verdict for v in result.verdicts} <= {
            Verdict.OVER_CONSTRAINED,
            Verdict.ERRORED,
            Verdict.UNASSESSED,
        }
        assert Verdict.SOUND not in {v.verdict for v in result.verdicts}


class TestADefendedPromiseReadsAsDefended:
    @pytest.mark.parametrize(
        "clause",
        [
            "order_id/not_null",
            "order_id/unique",
            "status/allowed_values",
            "amount/range_min",
            "amount/range_max",
            "code/regex",
            "customer_id/references",
            "<table>/min_rows",
        ],
    )
    def test_the_violation_is_caught(self, well_defended, clause):
        assert verdict_for(well_defended, clause) == Verdict.SOUND

    def test_the_boundary_is_where_the_ceiling_is_tested(self, well_defended):
        """101, not a billion. A check written with `>=` where the contract
        means `>` passes every gross violation and fails only at the edge."""
        detail = next(
            v.detail for v in well_defended.verdicts if v.clause == "amount/range_max"
        )

        assert "100.0001" in detail or "above the ceiling" in detail

    def test_a_foreign_key_is_answered_by_the_metric_that_existed_all_along(
        self, well_defended
    ):
        fired = next(
            v.fired
            for v in well_defended.verdicts
            if v.clause == "customer_id/references"
        )

        assert any("referential_integrity" in name for name in fired)


class TestTheGraderRefusesRatherThanGuesses:
    def test_a_promise_with_no_check_is_undefended_not_vacuous(self, tmp_path):
        """The distinction the whole register turns on. `vacuous` says a check
        exists and does nothing; `undefended` says no check was built. They call
        for different work and different people."""
        subject = contract(
            [
                ColumnDefinition(name="id", type="Int64", nullable=False),
                ColumnDefinition(name="customer_id", type="Int64", references="c.id"),
            ]
        )

        result = prove_contract(subject, tmp_path)

        assert verdict_for(result, "customer_id/references") == Verdict.UNDEFENDED

    def test_a_promise_declared_accepted_is_neither(self, tmp_path):
        subject = contract(
            [
                ColumnDefinition(name="id", type="Int64", nullable=False),
                ColumnDefinition(
                    name="customer_id",
                    type="Int64",
                    references="c.id",
                    accepted={"references": "parent is in another warehouse"},
                ),
            ]
        )

        result = prove_contract(subject, tmp_path)

        assert verdict_for(result, "customer_id/references") == Verdict.ACCEPTED
        assert result.actionable == []

    def test_a_kind_with_no_operator_is_never_reported_sound(self, tmp_path):
        """`min_validity` and an inert check cannot be counterexampled. Calling
        either sound would claim protection that was never demonstrated."""
        subject = contract(
            [ColumnDefinition(name="id", type="Int64", nullable=False)],
            sla=SLADefinition(quality=QualitySLA(min_validity=0.99)),
            checks=[ContractCheck(name="inert", metric="row_count")],
        )

        result = prove_contract(subject, tmp_path)

        for clause in ("<table>/min_validity", "<table>/inert_check"):
            assert verdict_for(result, clause) in {
                Verdict.UNDEFENDED,
                Verdict.UNGRADEABLE,
            }

    def test_a_mutation_that_broke_more_than_it_meant_to_is_refused(
        self, well_defended
    ):
        """Re-typing the foreign-key column to Float64 stops the integrity
        metric joining against an Int64 parent, so unrelated checks never run.
        Reading that as "the type check stayed quiet" would report a working
        `schema_match` vacuous."""
        verdict = verdict_for(well_defended, "customer_id/type")

        assert verdict in {Verdict.SOUND, Verdict.UNGRADEABLE}
        if verdict == Verdict.UNGRADEABLE:
            detail = next(
                v.detail
                for v in well_defended.verdicts
                if v.clause == "customer_id/type"
            )
            assert "isolate" in detail

    def test_not_graded_is_counted_apart_from_defended(self, well_defended):
        """Three states, kept apart everywhere they are reported. Folding the
        ungraded into either column is how a survey starts flattering itself."""
        graded = {v.verdict for v in well_defended.verdicts}

        assert Verdict.SOUND in graded
        assert not (
            {Verdict.UNGRADEABLE, Verdict.ERRORED, Verdict.UNASSESSED} & graded
            and well_defended.actionable
        ), "ungraded clauses must not be counted as findings"


class TestTheRegisterRatchets:
    def test_a_lost_defence_is_a_regression(self, tmp_path, parent):
        """The foreign key is defended with a parent and undefended without
        one. That is exactly the shape of a defence quietly disappearing."""
        from heldtospec.contracts.prove import build_register, compare

        subject = contract(
            [
                ColumnDefinition(name="id", type="Int64", nullable=False),
                ColumnDefinition(
                    name="customer_id", type="Int64", references="customers.id"
                ),
            ]
        )
        defended = prove_contract(
            subject, tmp_path / "a", reference_paths={"customers": parent}
        )
        committed = build_register(defended, engine="test")

        lost = prove_contract(subject, tmp_path / "b")
        gate = compare(committed, lost)

        assert not gate.ok
        assert [d.clause for d in gate.regressions] == ["customer_id/references"]

    def test_a_changed_promise_is_stale_not_passing(self, tmp_path):
        """The recorded verdict is not wrong, it is about something else.
        Treating it as a pass would let a contract be edited out from under its
        own evidence."""
        from heldtospec.contracts.prove import build_register, compare

        before = contract(
            [
                ColumnDefinition(
                    name="amount",
                    type="Float64",
                    nullable=False,
                    constraints=ColumnConstraint(max=100),
                )
            ]
        )
        after = contract(
            [
                ColumnDefinition(
                    name="amount",
                    type="Float64",
                    nullable=False,
                    constraints=ColumnConstraint(max=100000),
                )
            ]
        )
        committed = build_register(prove_contract(before, tmp_path / "a"), engine="t")

        gate = compare(committed, prove_contract(after, tmp_path / "b"))

        assert [d.clause for d in gate.stale] == ["amount/range_max"]
        assert gate.regressions == []

    def test_a_removed_promise_is_stale_too(self, tmp_path):
        """A register listing a clause the contract no longer makes is
        describing a contract that no longer exists."""
        from heldtospec.contracts.prove import build_register, compare

        before = contract(
            [
                ColumnDefinition(name="a", type="Int64", nullable=False),
                ColumnDefinition(name="b", type="Int64", nullable=False),
            ]
        )
        after = contract([ColumnDefinition(name="a", type="Int64", nullable=False)])
        committed = build_register(prove_contract(before, tmp_path / "a"), engine="t")

        gate = compare(committed, prove_contract(after, tmp_path / "b"))

        assert {d.clause for d in gate.stale} == {"b/type", "b/not_null"}

    def test_the_register_does_not_change_when_nothing_did(self, tmp_path, parent):
        """A baseline that reports a diff on every regeneration cannot be used
        as a baseline: the signal is buried in its own noise. No timestamps, no
        witness digest, no run detail at the top level."""
        from heldtospec.contracts.prove import build_register

        subject = contract(
            [ColumnDefinition(name="id", type="Int64", nullable=False, unique=True)]
        )

        first = build_register(prove_contract(subject, tmp_path / "a"), engine="t")
        second = build_register(prove_contract(subject, tmp_path / "b"), engine="t")

        assert first == second

    def test_an_improvement_is_reported_but_does_not_fail(self, tmp_path, parent):
        """A clause doing better than its recorded expectation is not a
        failure, but it does mean the baseline is looser than it needs to be --
        and a floor that is never raised is not a ratchet."""
        from heldtospec.contracts.prove import build_register, compare

        subject = contract(
            [
                ColumnDefinition(name="id", type="Int64", nullable=False),
                ColumnDefinition(
                    name="customer_id", type="Int64", references="customers.id"
                ),
            ]
        )
        committed = build_register(prove_contract(subject, tmp_path / "a"), engine="t")

        improved = prove_contract(
            subject, tmp_path / "b", reference_paths={"customers": parent}
        )
        gate = compare(committed, improved)

        assert [d.clause for d in gate.improvements] == ["customer_id/references"]
        assert gate.ok


class TestAMisdirectedAlarmIsNotAWorkingOne:
    """The verdict that guards a regression the compiler has already had once.

    `mapper.py` records having emitted a column's check at task level, so a
    contract declaring one key column unique failed on columns it had said
    nothing about. The check fires, the build goes red, and the person sent to
    investigate is looking at the wrong column. Counting that as a defence is
    how a suite reports protection it does not have.

    With scoping as it stands the situation cannot be reached from a contract:
    a column-scoped check reads its own column, so a mutation elsewhere has
    nothing to make it fire, and every attempt to construct one end-to-end
    grades `vacuous` instead -- correctly. The decision rule is therefore
    tested directly. An untested branch in the tool that finds untested
    branches would be a poor joke, and deleting the verdict would remove the
    only thing standing between a re-introduced scoping bug and a green report.
    """

    def test_a_check_on_another_column_does_not_count_as_this_ones_defence(
        self, tmp_path, monkeypatch
    ):
        from heldtospec.contracts.prove import grader

        subject = contract(
            [
                ColumnDefinition(name="a", type="Int64", nullable=False),
                ColumnDefinition(name="b", type="Int64", nullable=False),
            ]
        )

        real_run = grader._Executor.run

        def only_the_wrong_column_fires(self, frame, label):
            run = real_run(self, frame, label)
            if label.startswith("a__not_null"):
                # `a`'s own check stays silent; the check reading `b` fires.
                wrong = {
                    i
                    for i, check in enumerate(self.checks)
                    if check.column == "b" and check.clauses == ["b/not_null"]
                }
                return grader._Run(fired=wrong, errored=set(), exit_code=3)
            return run

        monkeypatch.setattr(grader._Executor, "run", only_the_wrong_column_fires)

        result = prove_contract(subject, tmp_path)

        verdict = next(v for v in result.verdicts if v.clause == "a/not_null")
        assert verdict.verdict == Verdict.MISATTRIBUTED
        assert verdict.fired == ["b/column_null_percentage"]

    def test_a_table_level_check_firing_is_not_misattribution(self, tmp_path):
        """A cell-level mutation moves every table-wide aggregate for reasons
        that are nobody's fault. Counting a row-count or schema check as a
        misdirected alarm would produce a false finding on essentially every
        contract that has both column promises and an SLA."""
        subject = contract(
            [ColumnDefinition(name="a", type="Int64", nullable=False)],
            sla=SLADefinition(completeness=CompletenessSLA(min_rows=10)),
        )

        result = prove_contract(subject, tmp_path)

        assert Verdict.MISATTRIBUTED not in {v.verdict for v in result.verdicts}


class TestAVerdictNoCodePathEmitsIsADeadPromise:
    """`inverted` was listed as an actionable defect and never produced.

    An obligation survey of this package's own tests found it: the verdict was
    exported, counted in `ACTIONABLE`, documented -- and no branch in the
    grader could reach it. A promise the code makes and nothing keeps, which is
    the same shape as the foreign key that motivated the whole tool.

    Rejecting good data and passing bad data are different defects with
    different fixes. Reporting a reversed comparison as merely over-constrained
    sends someone to loosen a threshold that needs turning round.
    """

    def test_a_check_that_fires_on_good_data_and_not_on_bad_is_inverted(
        self, tmp_path, monkeypatch
    ):
        from heldtospec.contracts.prove import grader

        subject = contract(
            [
                ColumnDefinition(
                    name="amount",
                    type="Float64",
                    nullable=False,
                    constraints=ColumnConstraint(max=100),
                )
            ]
        )
        real_run = grader._Executor.run

        def reversed_polarity(self, frame, label):
            run = real_run(self, frame, label)
            range_checks = {
                i
                for i, check in enumerate(self.checks)
                if "amount/range_max" in check.clauses
            }
            if label == "witness":
                # Fires on conforming data ...
                return grader._Run(fired=range_checks, errored=set(), exit_code=3)
            # ... and stays silent on the violation.
            return grader._Run(
                fired=run.fired - range_checks, errored=run.errored, exit_code=0
            )

        monkeypatch.setattr(grader._Executor, "run", reversed_polarity)

        result = prove_contract(subject, tmp_path)

        assert verdict_for(result, "amount/range_max") == Verdict.INVERTED

    def test_a_merely_strict_check_stays_over_constrained(self, tmp_path, monkeypatch):
        """The distinction has to cut both ways, or `inverted` just relabels
        every over-constrained check and the extra verdict buys nothing."""
        from heldtospec.contracts.prove import grader

        subject = contract(
            [
                ColumnDefinition(
                    name="amount",
                    type="Float64",
                    nullable=False,
                    constraints=ColumnConstraint(max=100),
                )
            ]
        )
        real_run = grader._Executor.run

        def always_fires(self, frame, label):
            real_run(self, frame, label)
            everything = {
                i
                for i, check in enumerate(self.checks)
                if "amount/range_max" in check.clauses
            }
            return grader._Run(fired=everything, errored=set(), exit_code=3)

        monkeypatch.setattr(grader._Executor, "run", always_fires)

        result = prove_contract(subject, tmp_path)

        assert verdict_for(result, "amount/range_max") == Verdict.OVER_CONSTRAINED

    def test_every_actionable_verdict_has_a_test_that_produces_it(self):
        """The survey that found the gap, kept as a test so it cannot reopen.

        A verdict counted as a finding but unreachable inflates nothing and
        catches nothing -- it just sits in the docs implying coverage that does
        not exist.
        """
        from pathlib import Path

        from heldtospec.contracts.prove import ACTIONABLE

        suite = "\n".join(p.read_text() for p in Path("tests/contracts").glob("*.py"))
        constants = {v: k for k, v in vars(Verdict).items() if isinstance(v, str)}

        unexercised = [v for v in ACTIONABLE if f"Verdict.{constants[v]}" not in suite]

        assert unexercised == []


class TestTheRegisterSurvivesDisk:
    def test_a_written_register_reads_back_identical(self, tmp_path):
        """The CLI's whole ratchet runs through this round trip, and a format
        that loses a clause digest on the way to disk turns every stale verdict
        into a silent pass."""
        from heldtospec.contracts.prove import (
            build_register,
            load_register,
            write_register,
        )

        subject = contract(
            [ColumnDefinition(name="id", type="Int64", nullable=False, unique=True)]
        )
        register = build_register(prove_contract(subject, tmp_path / "p"), engine="t")

        path = tmp_path / "nested" / "soundness.json"
        write_register(path, register)

        assert load_register(path) == register

    def test_the_file_ends_with_a_newline(self, tmp_path):
        """It is committed and diffed. A missing trailing newline makes every
        subsequent change show as touching the last clause."""
        from heldtospec.contracts.prove import write_register

        path = tmp_path / "soundness.json"
        write_register(path, {"schema_version": "1.0", "clauses": []})

        assert path.read_text().endswith("}\n")


class TestAnExpectationPinsAPromiseRatherThanSilencingIt:
    """`expected_verdict` is what stops the honest remainder going permanently red.

    Some promises genuinely cannot be counterexampled -- an arbitrary SQL rule,
    a parent table that lives somewhere else -- and a report listing them as
    failures on every run is a report people learn to filter. Recording the
    expectation converts them into a baseline the gate holds.

    It was described three times in the RFC as exactly that, implemented, and
    covered by no test. It also did not work: an expectation for one actionable
    verdict silently accepted *any* other actionable verdict, so recording
    `undefended` would let a later broken check that graded `vacuous` through
    green. A pin that accepts anything is a silencer.
    """

    @staticmethod
    def _register(clause: str, verdict: str, expected: str | None = None):
        entry = {
            "clause": clause,
            "verdict": verdict,
            "clause_digest": "sha256:fixed",
        }
        if expected:
            entry["expected_verdict"] = expected
        return {"schema_version": "1.0", "clauses": [entry]}

    @staticmethod
    def _result(clause: str, verdict: str):
        from heldtospec.contracts.prove.grader import ClauseVerdict, ProofResult

        return ProofResult(
            "c",
            "1",
            [
                ClauseVerdict(
                    clause=clause,
                    kind="references",
                    column="customer_id",
                    answered_by="checker",
                    verdict=verdict,
                    detail="d",
                    clause_digest="sha256:fixed",
                )
            ],
        )

    def test_a_promise_at_its_recorded_expectation_does_not_fail_the_gate(self):
        from heldtospec.contracts.prove import compare

        gate = compare(
            self._register("customer_id/references", "undefended", "undefended"),
            self._result("customer_id/references", "undefended"),
        )

        assert gate.ok
        assert gate.regressions == []

    def test_without_an_expectation_the_same_finding_still_holds_the_baseline(self):
        """A recorded `undefended` with no expectation is a fact, not a
        licence. It only stops failing the gate once someone writes down that
        it is meant to stay that way."""
        from heldtospec.contracts.prove import compare

        gate = compare(
            self._register("customer_id/references", "undefended"),
            self._result("customer_id/references", "undefended"),
        )

        assert gate.ok

    def test_outgrowing_the_expectation_is_reported_so_the_floor_can_rise(self):
        from heldtospec.contracts.prove import compare

        gate = compare(
            self._register("customer_id/references", "undefended", "undefended"),
            self._result("customer_id/references", "sound"),
        )

        assert gate.ok
        assert [d.clause for d in gate.improvements] == ["customer_id/references"]

    def test_a_different_defect_is_not_covered_by_the_expectation(self):
        """The case that made the pin a silencer. `undefended` means no check
        was built; `vacuous` means one was and it cannot fail. Somebody added a
        check that does not work, and the gate must not call that unchanged."""
        from heldtospec.contracts.prove import compare

        gate = compare(
            self._register("customer_id/references", "undefended", "undefended"),
            self._result("customer_id/references", "vacuous"),
        )

        assert not gate.ok
        assert [d.kind for d in gate.regressions] == ["changed"]
        assert "no longer describes" in gate.regressions[0].message

    def test_an_expectation_cannot_excuse_a_clause_that_was_working(self):
        """Recording `expected_verdict: undefended` against a clause currently
        `sound` would be a way to pre-authorise losing its defence."""
        from heldtospec.contracts.prove import compare

        gate = compare(
            self._register("customer_id/references", "sound"),
            self._result("customer_id/references", "undefended"),
        )

        assert not gate.ok
        assert [d.kind for d in gate.regressions] == ["regression"]


class TestTheWitnessIsReproducible:
    """Two runs of the same contract must grade the same data.

    Every verdict in the register is evidence about a specific witness. If the
    witness moved between runs, a verdict that changed says nothing about the
    contract -- and the digest that pins a verdict to its clause would be
    pinning it to a promise graded against data nobody can reconstruct.
    """

    def test_the_same_seed_builds_the_same_witness(self):
        from heldtospec.contracts.clauses import enumerate_clauses
        from heldtospec.contracts.prove import build_witness

        subject = contract(
            [
                ColumnDefinition(name="id", type="Int64", nullable=False, unique=True),
                ColumnDefinition(
                    name="code",
                    type="String",
                    constraints=ColumnConstraint(regex=r"^[A-Z]{3}$"),
                ),
                ColumnDefinition(
                    name="amount",
                    type="Float64",
                    constraints=ColumnConstraint(min=0, max=100),
                ),
            ]
        )
        clauses = enumerate_clauses(subject)

        first = build_witness(clauses, seed=7)
        second = build_witness(clauses, seed=7)

        assert first.equals(second)

    def test_a_different_seed_builds_different_data(self):
        """Guard on the guard: if the generator ignored the seed entirely, the
        test above would pass for the wrong reason."""
        from heldtospec.contracts.clauses import enumerate_clauses
        from heldtospec.contracts.prove import build_witness

        subject = contract(
            [
                ColumnDefinition(
                    name="amount",
                    type="Float64",
                    constraints=ColumnConstraint(min=0, max=100),
                )
            ]
        )
        clauses = enumerate_clauses(subject)

        assert not build_witness(clauses, seed=1).equals(build_witness(clauses, seed=2))

    def test_a_row_floor_is_respected_with_room_to_truncate(self):
        """The `min_rows` counterexample removes a row. A witness generated at
        exactly the floor would have nothing to spare, and truncation would
        produce a frame that violates the floor for the wrong reason."""
        from heldtospec.contracts.clauses import enumerate_clauses
        from heldtospec.contracts.prove import build_witness

        subject = contract(
            [ColumnDefinition(name="id", type="Int64", nullable=False)],
            sla=SLADefinition(completeness=CompletenessSLA(min_rows=200)),
        )

        witness = build_witness(enumerate_clauses(subject))

        assert witness.height > 200


class TestAWitnessThatCannotBeBuiltIsSaidSoNotFaked:
    """The generator padded a shortfall, and the user got blamed for it.

    A column declared unique whose pattern has fewer inhabitants than the
    witness has rows cannot be satisfied. The generator used to fill the gap by
    repeating a value -- producing a frame that violated the very `unique`
    clause it was built from. The uniqueness check then fired on the baseline,
    and the grader reported it `over_constrained`: a working check accused of
    rejecting conforming data, because the generator could not produce any.

    Found by mutation testing the generator, which scored 46% and left the
    padding branch unexercised. Nothing in the suite reached it.
    """

    UNSATISFIABLE = [
        ColumnDefinition(
            name="code",
            type="String",
            nullable=False,
            unique=True,
            constraints=ColumnConstraint(regex=r"^[AB]$"),
        )
    ]

    def test_the_generator_refuses_rather_than_repeating_a_value(self):
        from heldtospec.contracts.clauses import enumerate_clauses
        from heldtospec.contracts.prove import build_witness
        from heldtospec.contracts.prove.witness import WitnessUnsatisfiable

        clauses = enumerate_clauses(contract(self.UNSATISFIABLE))

        with pytest.raises(WitnessUnsatisfiable, match="distinct values"):
            build_witness(clauses)

    def test_the_refusal_names_the_column_and_the_pattern(self):
        """A refusal without a reason is indistinguishable from a clause
        nobody looked at, and this one is fixable -- the author needs to know
        which column and which pattern."""
        from heldtospec.contracts.clauses import enumerate_clauses
        from heldtospec.contracts.prove import build_witness
        from heldtospec.contracts.prove.witness import WitnessUnsatisfiable

        with pytest.raises(WitnessUnsatisfiable) as raised:
            build_witness(enumerate_clauses(contract(self.UNSATISFIABLE)))

        message = str(raised.value)
        assert "code" in message and "[AB]" in message

    def test_the_grader_reports_unassessed_rather_than_blaming_a_check(self, tmp_path):
        """The verdict that matters. Not `over_constrained` -- that would name
        the check as the defect. Not `sound` either. Unassessed, with the
        reason, because nothing was observed."""
        result = prove_contract(contract(self.UNSATISFIABLE), tmp_path)

        verdicts = {v.verdict for v in result.verdicts}
        assert verdicts == {Verdict.UNASSESSED}
        assert Verdict.OVER_CONSTRAINED not in verdicts
        assert all("no witness could be built" in v.detail for v in result.verdicts)

    def test_a_pattern_with_room_to_spare_still_builds(self):
        """The other side: refusing has to be rare and specific, or every
        regex column becomes ungradeable."""
        from heldtospec.contracts.clauses import enumerate_clauses
        from heldtospec.contracts.prove import build_witness

        roomy = [
            ColumnDefinition(
                name="code",
                type="String",
                nullable=False,
                unique=True,
                constraints=ColumnConstraint(regex=r"^[A-Z]{4}$"),
            )
        ]

        witness = build_witness(enumerate_clauses(contract(roomy)))

        assert witness["code"].n_unique() == witness.height


class TestTheRegisterSummaryCounts:
    def test_each_verdict_is_counted_once_per_clause(self, tmp_path):
        """The summary is the only part of the register most people read. A
        count that drifts from the clause list makes the whole file suspect,
        and nothing else in the file would contradict it."""
        from collections import Counter

        from heldtospec.contracts.prove import build_register

        subject = contract(
            [
                ColumnDefinition(name="a", type="Int64", nullable=False, unique=True),
                ColumnDefinition(name="b", type="Int64", references="p.id"),
            ]
        )
        result = prove_contract(subject, tmp_path)

        register = build_register(result, engine="t")

        recounted = Counter(c["verdict"] for c in register["clauses"])
        assert register["summary"]["by_verdict"] == dict(sorted(recounted.items()))
        assert register["summary"]["clauses"] == len(register["clauses"])
        assert sum(register["summary"]["by_verdict"].values()) == len(
            register["clauses"]
        )
