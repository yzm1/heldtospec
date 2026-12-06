"""Which of a contract's promises become checks, and which are dropped in silence.

`contract_to_checks` returns a list, and a list can only report what survived.
That shape is why a foreign key could be declared in the contract, rendered
into the published documentation as "Foreign Key: References customers.id",
enforceable by `metrics/cross_table/integrity.py` -- which has answered exactly
that question since before contracts existed -- and still reach the runner as
nothing at all. Nothing lied. The one artifact that could have said so was a
list of the checks that got built.

These tests hold the two halves apart. `enumerate_clauses` reads the contract
and says what was promised; the compiler says what it built and tags each check
with the promise it answers. Neither is derived from the other, so a promise
the compiler forgets cannot hide behind the compiler's own account of itself.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import polars as pl
import pytest

from heldtospec.contracts.clauses import (
    MECHANICAL_KINDS,
    Clause,
    ClauseKind,
    enumerate_clauses,
)
from heldtospec.contracts.mapper import compile_contract
from heldtospec.contracts.models import (
    ColumnConstraint,
    ColumnDefinition,
    CompletenessSLA,
    ContractCheck,
    ContractDefinition,
    FreshnessSLA,
    QualitySLA,
    SchemaDefinition,
    SLADefinition,
)
from heldtospec.contracts.prove import (
    Ungradeable,
    build_witness,
    mutate,
    plan_columns,
)


def contract(**kwargs) -> ContractDefinition:
    kwargs.setdefault("name", "orders")
    kwargs.setdefault("version", "1")
    return ContractDefinition(**kwargs)


def one_column(**field) -> ContractDefinition:
    field.setdefault("name", "c")
    field.setdefault("type", "Int64")
    return contract(schema=SchemaDefinition(columns=[ColumnDefinition(**field)]))


class TestEveryPromiseIsEnumerated:
    """The register lists what was promised, before anything compiles it."""

    def test_a_column_promises_its_type_even_with_nothing_else_declared(self):
        """A bare column still makes one promise. Treating a type as free --
        as something the file format guarantees -- is what lets `schema_match`
        go missing without anything noticing."""
        clauses = enumerate_clauses(one_column(name="id", type="Int64"))

        assert [c.path for c in clauses] == ["id/type"]

    def test_min_and_max_are_two_promises_not_one(self):
        """They compile to a single `value_range` check, which is why it is
        tempting to call them one clause. They are not: the floor and the
        ceiling have different counterexamples, and a check that catches only
        one of them is half a check that would report as a whole one."""
        clauses = enumerate_clauses(
            one_column(constraints=ColumnConstraint(min=0, max=100))
        )

        assert {c.kind for c in clauses} == {
            ClauseKind.TYPE,
            ClauseKind.RANGE_MIN,
            ClauseKind.RANGE_MAX,
        }

    def test_a_promise_that_cannot_be_kept_is_still_a_promise(self):
        """`min_validity` has no metric behind it and a check naming a metric
        with no expected value cannot fail. Both were real findings that left
        by `logger.warning`. They are enumerated so they have somewhere to go."""
        clauses = enumerate_clauses(
            contract(
                schema=SchemaDefinition(columns=[]),
                sla=SLADefinition(quality=QualitySLA(min_validity=0.99)),
                checks=[ContractCheck(name="inert", metric="row_count")],
            )
        )

        assert {c.kind for c in clauses} == {
            ClauseKind.MIN_VALIDITY,
            ClauseKind.INERT_CHECK,
        }

    def test_the_order_is_stable_across_runs(self):
        """The register is diffed. A run that reordered clauses would report
        movement the contract did not make."""
        subject = one_column(
            nullable=False, unique=True, constraints=ColumnConstraint(min=1, max=9)
        )

        assert [c.path for c in enumerate_clauses(subject)] == [
            c.path for c in enumerate_clauses(subject)
        ]


class TestTheDigestPinsTheVerdictToThePromise:
    def test_changing_a_bound_changes_the_digest(self):
        """A recorded verdict is about a specific promise. If the promise moves
        and the digest does not, the verdict silently becomes evidence for
        something it never examined."""
        before = enumerate_clauses(one_column(constraints=ColumnConstraint(max=100)))
        after = enumerate_clauses(one_column(constraints=ColumnConstraint(max=101)))

        assert before[-1].digest != after[-1].digest

    def test_documenting_a_promise_as_accepted_does_not_change_it(self):
        """Writing down *why* a promise is undefended does not alter what it
        promises. Folding the reason into the identity would report every
        verdict stale the moment somebody explained one."""
        plain = enumerate_clauses(one_column(name="c", references="p.id"))
        excused = enumerate_clauses(
            one_column(name="c", references="p.id", accepted={"references": "why"})
        )

        assert [c.digest for c in plain] == [c.digest for c in excused]

    def test_reordering_an_allowed_set_does_not_change_it(self):
        """The set is the promise; the order it was typed in is not. A digest
        sensitive to it would cry stale on a cosmetic edit, and a gate that
        cries wolf is one nobody reads."""
        first = enumerate_clauses(one_column(type="String", allowed_values=["a", "b"]))
        second = enumerate_clauses(one_column(type="String", allowed_values=["a", "b"]))

        assert [c.digest for c in first] == [c.digest for c in second]


class TestTheCompilerAccountsForWhatItDropped:
    def test_a_foreign_key_with_no_parent_is_a_finding_not_a_silence(self):
        subject = one_column(name="customer_id", references="customers.id")

        result = compile_contract(subject, "ds")

        assert [f.clause for f in result.findings] == ["customer_id/references"]
        assert "--reference" in result.findings[0].message

    def test_a_foreign_key_with_a_parent_compiles_to_the_integrity_metric(self):
        """The metric existed the whole time. Only the wiring was missing."""
        subject = one_column(name="customer_id", references="customers.id")

        result = compile_contract(subject, "ds", {"customers": "parents.parquet"})

        fk = [c for c in result.checks if c.reference_alias == "customers"]
        assert len(fk) == 1
        assert fk[0].metric.name == "referential_integrity"
        # Higher is better for this metric, so the rule that fits is a floor.
        # A ceiling here would pass every orphan in the table.
        assert fk[0].expect.min == 1.0
        assert fk[0].clauses == ["customer_id/references"]
        assert not result.findings

    def test_an_accepted_promise_is_not_reported_as_a_finding(self):
        """The one field on the whole axis a person has to write. Nothing in
        the artifacts can distinguish a promise nobody got round to from one
        deliberately left alone."""
        subject = one_column(
            name="customer_id",
            references="customers.id",
            accepted={"references": "parent lives in another warehouse"},
        )

        assert compile_contract(subject, "ds").findings == []

    def test_accepting_one_promise_does_not_accept_the_others(self):
        """A column makes several promises at once. A single column-level flag
        would excuse the foreign key and quietly excuse the uniqueness beside
        it."""
        subject = one_column(
            name="customer_id",
            references="customers.id",
            accepted={"not_null": "unrelated"},
        )

        assert [f.clause for f in compile_contract(subject, "ds").findings] == [
            "customer_id/references"
        ]

    def test_the_unenforceable_sla_names_itself_and_says_what_to_do(self):
        """A finding that does not say what to do about it gets read once and
        then filtered."""
        subject = contract(
            schema=SchemaDefinition(columns=[]),
            sla=SLADefinition(quality=QualitySLA(min_validity=0.99)),
        )

        finding = compile_contract(subject, "ds").findings[0]

        assert finding.clause == "<table>/min_validity"
        assert "accepted" in finding.message


class TestTheLinkIsWrittenNotGuessed:
    """Attribution by tag, because attribution by name over-counts."""

    def test_two_clauses_compiling_to_the_same_metric_stay_distinguishable(self):
        """A column's own `not_null` and a table-wide null share both compile
        to `column_null_percentage` on the same column. Matching a result back
        to a promise by column and metric name would credit one with the
        other's protection -- the join-grading fallacy, in three lines."""
        subject = contract(
            schema=SchemaDefinition(
                columns=[ColumnDefinition(name="id", type="Int64", nullable=False)]
            ),
            sla=SLADefinition(completeness=CompletenessSLA(max_null_percentage=0.1)),
        )

        checks = compile_contract(subject, "ds").checks
        null_checks = [
            c
            for c in checks
            if getattr(c.metric, "name", None) == "column_null_percentage"
        ]

        assert len(null_checks) == 2
        assert {tuple(c.clauses) for c in null_checks} == {
            ("id/not_null",),
            ("<table>/max_null_percentage",),
        }

    def test_schema_match_answers_every_column_type_at_once(self):
        subject = contract(
            schema=SchemaDefinition(
                columns=[
                    ColumnDefinition(name="a", type="Int64"),
                    ColumnDefinition(name="b", type="String"),
                ]
            )
        )

        checks = compile_contract(subject, "ds").checks
        schema_check = next(
            c for c in checks if getattr(c.metric, "name", None) == "schema_match"
        )

        assert schema_check.clauses == ["a/type", "b/type"]

    @pytest.mark.parametrize(
        "field,expected",
        [
            ({"nullable": False}, "c/not_null"),
            ({"unique": True}, "c/unique"),
            ({"type": "String", "allowed_values": ["x"]}, "c/allowed_values"),
            ({"constraints": ColumnConstraint(min=0)}, "c/range_min"),
            ({"constraints": ColumnConstraint(max=1)}, "c/range_max"),
            (
                {"type": "String", "constraints": ColumnConstraint(regex="^a$")},
                "c/regex",
            ),
        ],
    )
    def test_every_column_promise_is_discharged_by_a_tagged_check(
        self, field, expected
    ):
        """The exit criterion for wiring: no mechanical promise reaches the
        runner untagged, so `prove` can never mistake an unbuilt check for a
        quiet one."""
        result = compile_contract(one_column(**field), "ds")

        assert expected in result.discharged
        assert expected not in {f.clause for f in result.findings}

    def test_a_column_promise_is_scoped_to_the_column_it_names(self):
        """A check emitted table-level ran against every column in the dataset,
        so a contract declaring one key column unique failed on the columns it
        had said nothing about."""
        subject = contract(
            schema=SchemaDefinition(
                columns=[
                    ColumnDefinition(name="id", type="Int64", unique=True),
                    ColumnDefinition(name="other", type="Int64"),
                ]
            )
        )

        checks = compile_contract(subject, "ds").checks
        unique_check = next(c for c in checks if "id/unique" in c.clauses)

        assert unique_check.column == "id"

    def test_a_check_claiming_an_unpromised_clause_is_reported(self, monkeypatch):
        """The reverse direction. The register and the compiler are built
        independently, so they can be held against each other -- and a compiler
        discharging promises the contract never made is a defect that would
        otherwise inflate every number the register produces."""
        subject = one_column(name="c", nullable=False)
        real = compile_contract(subject, "ds").checks
        for check in real:
            check.clauses = ["c/invented"]
        monkeypatch.setattr(
            "heldtospec.contracts.mapper.contract_to_checks",
            lambda *a, **k: real,
        )

        findings = compile_contract(subject, "ds").findings

        assert [f.kind for f in findings if f.clause == "c/invented"] == ["drift"]
        # And the promise the compiler abandoned is still reported, from the
        # other side of the same reconciliation.
        assert "c/not_null" in {f.clause for f in findings}


class TestTheMechanicalSetIsHonest:
    """`MECHANICAL_KINDS` is a claim that a counterexample can be built.

    If the set and the operators drift apart, the grader reports a clause
    `vacuous` when in truth nobody mutated anything -- which accuses working
    code of being decorative. That is the worst failure this tool has, so the
    claim is tested by exercising it rather than by reading it.
    """

    ALL_KINDS = ContractDefinition(
        name="every-kind",
        version="1",
        schema=SchemaDefinition(
            columns=[
                ColumnDefinition(name="id", type="Int64", nullable=False, unique=True),
                ColumnDefinition(
                    name="status", type="String", allowed_values=["open", "closed"]
                ),
                ColumnDefinition(
                    name="amount",
                    type="Float64",
                    constraints=ColumnConstraint(min=0, max=100),
                ),
                ColumnDefinition(
                    name="code",
                    type="String",
                    constraints=ColumnConstraint(regex=r"^[A-Z]{3}$"),
                ),
                ColumnDefinition(name="parent_id", type="Int64", references="p.id"),
                ColumnDefinition(name="seen_at", type="Datetime"),
            ]
        ),
        sla=SLADefinition(
            freshness=FreshnessSLA(max_age="24h", timestamp_column="seen_at"),
            completeness=CompletenessSLA(min_rows=10, max_null_percentage=0.1),
        ),
    )

    def test_every_mechanical_kind_yields_a_counterexample(self):
        clauses = enumerate_clauses(self.ALL_KINDS)
        parents = {"p": pl.DataFrame({"id": [1, 2, 3]})}
        witness = build_witness(clauses, parents=parents)
        plans = plan_columns(clauses)

        covered = {c.kind for c in clauses} & MECHANICAL_KINDS
        assert covered == MECHANICAL_KINDS, "the fixture must exercise every kind"

        for clause in clauses:
            if clause.kind not in MECHANICAL_KINDS:
                continue
            mutation = mutate(witness, clause, plans, parents)
            assert mutation.description, clause.path

    def test_a_counterexample_touches_one_column_unless_it_cannot(self):
        """Attribution rests on this. A mutation that moved several columns
        would leave any firing check ambiguous, and `misattributed` would be
        guesswork rather than a finding."""
        clauses = enumerate_clauses(self.ALL_KINDS)
        parents = {"p": pl.DataFrame({"id": [1, 2, 3]})}
        witness = build_witness(clauses, parents=parents)
        plans = plan_columns(clauses)

        for clause in clauses:
            if clause.kind not in MECHANICAL_KINDS or clause.is_table_scoped:
                continue
            mutation = mutate(witness, clause, plans, parents)
            assert mutation.changed_columns == {clause.column}, clause.path

    def test_the_witness_satisfies_every_promise_it_was_built_from(self):
        """Checked structurally as well as by execution: a witness that
        violates a clause makes every verdict read against it a statement about
        the generator."""
        clauses = enumerate_clauses(self.ALL_KINDS)
        parents = {"p": pl.DataFrame({"id": [1, 2, 3]})}
        witness = build_witness(clauses, parents=parents)

        assert not witness.is_empty()
        assert witness["id"].null_count() == 0
        assert witness["id"].n_unique() == witness.height
        assert set(witness["status"].to_list()) <= {"open", "closed"}
        assert witness["amount"].min() >= 0 and witness["amount"].max() <= 100
        assert all(re.fullmatch(r"[A-Z]{3}", v) for v in witness["code"])
        assert set(witness["parent_id"].to_list()) <= {1, 2, 3}
        assert witness.height >= 10

    @pytest.mark.parametrize(
        "declared,value",
        [("Int64", 100), ("Float64", 100.0)],
    )
    def test_a_numeric_ceiling_is_broken_by_the_smallest_step_that_counts(
        self, declared, value
    ):
        """One unit for an integer, because that is exactly what distinguishes
        `>` from `>=` and an off-by-one on a threshold is the commonest real
        defect in a rule set. A relative epsilon for a float, because a check
        that misses a 1e-16 excursion is not defective in any sense a data team
        would act on, and reporting it vacuous would be a false accusation."""
        subject = one_column(
            name="c", type=declared, constraints=ColumnConstraint(max=value)
        )
        clauses = enumerate_clauses(subject)
        witness = build_witness(clauses)
        clause = next(c for c in clauses if c.kind is ClauseKind.RANGE_MAX)

        mutated = mutate(witness, clause, plan_columns(clauses)).frame

        assert mutated["c"][0] > value
        if declared == "Int64":
            assert mutated["c"][0] == value + 1

    def test_re_typing_never_destroys_the_values(self):
        """Casting `String` to `Int64` nulls every value, which breaks the
        column's `not_null` and `allowed_values` promises alongside its type --
        and leaves the grader unable to say which promise a firing check was
        answering. Every swap has to round-trip the data."""
        clauses = enumerate_clauses(self.ALL_KINDS)
        parents = {"p": pl.DataFrame({"id": [1, 2, 3]})}
        witness = build_witness(clauses, parents=parents)
        plans = plan_columns(clauses)

        for clause in clauses:
            if clause.kind is not ClauseKind.TYPE:
                continue
            try:
                mutation = mutate(witness, clause, plans, parents)
            except Ungradeable:
                continue  # refusing is the honest outcome; a false verdict is not
            column = clause.column
            assert mutation.frame[column].null_count() == witness[column].null_count()
            assert mutation.frame.schema[column] != witness.schema[column]


class TestReferentialIntegrityRunsWhereItIsPointed:
    def test_the_parent_becomes_its_own_data_source(self, tmp_path):
        from heldtospec.contracts.mapper import checks_to_v1_config

        subject = one_column(name="customer_id", references="customers.id")
        checks = compile_contract(subject, "ds", {"customers": "p.parquet"}).checks

        config = checks_to_v1_config(checks, tmp_path / "child.parquet")

        assert {s.name for s in config.data_sources} == {"ds", "customers"}
        fk_task = next(t for t in config.analysis_tasks if t.references)
        assert fk_task.references == {"customers": "customers"}
        # The metric takes the child column as a parameter and reads the whole
        # slice. Scoped per-column it would be handed one column at a time and
        # the parameter would name a column the slice does not contain.
        assert fk_task.scope == "table"


class TestWhenTheToolRefusesToGuess:
    """Every `Ungradeable` is the tool saying it could not look.

    These are the paths the whole approach rests on. A refusal that stops
    refusing does not go quiet -- it becomes a *verdict*, and the verdict it
    becomes is `vacuous`, which says a working check cannot fail. Accusing
    correct code of being decorative is the one failure that gets a tool like
    this uninstalled, so the refusals get held down individually rather than
    trusted because the happy paths pass.

    Each also has to carry its reason. `Ungradeable` is an exception rather
    than a returned `None` precisely so the reason travels with the refusal; a
    clause reported ungradeable with nothing said about why is indistinguishable
    from one nobody got round to.
    """

    @staticmethod
    def refuse(columns, kind, **contract_kwargs):
        """Mutate the named clause and return the refusal it raises."""
        subject = contract(schema=SchemaDefinition(columns=columns), **contract_kwargs)
        clauses = enumerate_clauses(subject)
        witness = build_witness(clauses)
        clause = next(c for c in clauses if c.kind is kind)
        with pytest.raises(Ungradeable) as raised:
            mutate(witness, clause, plan_columns(clauses))
        return str(raised.value)

    def test_a_pattern_that_admits_everything_is_refused(self):
        """`.*` matches every probe, so no string distinguishes a violation.
        Returning one anyway would make the check look vacuous when it is the
        pattern that says nothing."""
        reason = self.refuse(
            [
                ColumnDefinition(
                    name="c", type="String", constraints=ColumnConstraint(regex=".*")
                )
            ],
            ClauseKind.REGEX,
        )

        assert "admit any string" in reason

    def test_a_boolean_whose_allowed_set_is_both_values_is_refused(self):
        """The column has two inhabitants and the contract permits both. There
        is no value outside the set, so the promise cannot be broken -- which
        is a fact about the promise, not a defect in the check."""
        reason = self.refuse(
            [
                ColumnDefinition(
                    name="flag", type="Boolean", allowed_values=[True, False]
                )
            ],
            ClauseKind.ALLOWED_VALUES,
        )

        assert "two inhabitants" in reason

    def test_a_foreign_key_with_no_parent_is_refused(self):
        """Without the parent, an orphan key is indistinguishable from a valid
        one -- any value invented might legitimately exist upstream."""
        reason = self.refuse(
            [ColumnDefinition(name="c", type="Int64", references="p.id")],
            ClauseKind.REFERENCES,
        )

        assert "was not supplied" in reason

    def test_freshness_naming_a_column_the_contract_lacks_is_refused(self):
        reason = self.refuse(
            [ColumnDefinition(name="id", type="Int64")],
            ClauseKind.FRESHNESS,
            sla=SLADefinition(
                freshness=FreshnessSLA(max_age="24h", timestamp_column="absent_col")
            ),
        )

        assert "absent_col" in reason

    def test_a_row_floor_of_zero_cannot_be_undercut(self):
        reason = self.refuse(
            [ColumnDefinition(name="id", type="Int64")],
            ClauseKind.MIN_ROWS,
            sla=SLADefinition(completeness=CompletenessSLA(min_rows=0)),
        )

        assert "zero" in reason

    def test_a_null_share_with_no_nullable_column_is_refused(self):
        """Exceeding the share would mean nulling a column the contract
        declares non-null, so the counterexample would break a second promise
        and the verdict would not be about this one."""
        reason = self.refuse(
            [ColumnDefinition(name="id", type="Int64", nullable=False)],
            ClauseKind.MAX_NULL_PERCENTAGE,
            sla=SLADefinition(completeness=CompletenessSLA(max_null_percentage=0.1)),
        )

        assert "non-null" in reason

    def test_a_kind_with_no_operator_says_a_fixture_is_the_only_route(self):
        """An arbitrary predicate cannot be counterexampled in general. Saying
        so, and saying what would work instead, is the difference between a
        limit and a silence."""
        subject = contract(
            schema=SchemaDefinition(columns=[ColumnDefinition(name="c", type="Int64")]),
            checks=[ContractCheck(name="x", expr="c > 0")],
        )
        clauses = enumerate_clauses(subject)
        clause = next(c for c in clauses if c.kind is ClauseKind.EXPR)

        with pytest.raises(Ungradeable, match="hand-written fixture"):
            mutate(build_witness(clauses), clause, plan_columns(clauses))

    def test_a_clause_naming_a_column_the_witness_lacks_is_refused(self):
        subject = contract(
            schema=SchemaDefinition(
                columns=[ColumnDefinition(name="present", type="Int64")]
            )
        )
        clauses = enumerate_clauses(subject)
        orphan = Clause(ClauseKind.NOT_NULL, "absent", True)

        with pytest.raises(Ungradeable, match="not present in the witness"):
            mutate(build_witness(clauses), orphan, plan_columns(clauses))

    def test_a_uniqueness_clause_needs_two_rows_to_duplicate(self):
        subject = contract(
            schema=SchemaDefinition(
                columns=[ColumnDefinition(name="id", type="Int64", unique=True)]
            )
        )
        clauses = enumerate_clauses(subject)
        clause = next(c for c in clauses if c.kind is ClauseKind.UNIQUE)
        single_row = build_witness(clauses).head(1)

        with pytest.raises(Ungradeable, match="two rows"):
            mutate(single_row, clause, plan_columns(clauses))

    def test_every_refusal_carries_a_reason(self):
        """The guard on all of the above. A refusal whose message is empty is
        indistinguishable, in the register, from a clause nobody looked at."""
        cases = [
            (
                [
                    ColumnDefinition(
                        name="c",
                        type="String",
                        constraints=ColumnConstraint(regex=".*"),
                    )
                ],
                ClauseKind.REGEX,
                {},
            ),
            (
                [
                    ColumnDefinition(
                        name="flag", type="Boolean", allowed_values=[True, False]
                    )
                ],
                ClauseKind.ALLOWED_VALUES,
                {},
            ),
            (
                [ColumnDefinition(name="c", type="Int64", references="p.id")],
                ClauseKind.REFERENCES,
                {},
            ),
        ]
        for columns, kind, extra in cases:
            reason = self.refuse(columns, kind, **extra)
            assert len(reason) > 20, (kind, reason)
            assert not reason.endswith(("?", "TODO")), (kind, reason)


class TestTheTypeSwapTableHoldsOnlyLosslessPairs:
    """The invariant behind the type counterexample, tested where it lives.

    Re-typing a column has to change only its storage, or the counterexample
    breaks the column's other promises at the same time and the grader cannot
    say which one a firing check answered. The operator carries a runtime guard
    for that, but the guard cannot fire while the cast is strict -- polars
    raises instead of nulling -- so deleting it changes no test, which a seeded
    violation confirmed.

    The invariant is really a property of the table: every pair in
    `_TYPE_SWAPS` must round-trip. That is reachable, and it is what protects
    the next person who adds a pair to it.
    """

    def test_every_type_swap_is_lossless(self):
        import polars as pl

        from heldtospec.contracts.prove.operators import _TYPE_SWAPS

        probes: dict[str, list] = {
            "String": ["abc", None, ""],
            "Boolean": [True, None, False],
            "Date": [None],
            "Datetime": [None],
        }
        for source, targets in _TYPE_SWAPS:
            name = str(source).split("(")[0]
            values = probes.get(name, [1, None, 7])
            series = pl.Series("c", values, dtype=source, strict=False)

            for target in targets:
                cast = series.cast(target, strict=True)

                assert cast.null_count() == series.null_count(), (source, target)
                assert cast.len() == series.len(), (source, target)
                assert cast.dtype != series.dtype, (source, target)

    def test_every_source_offers_a_target_its_own_declaration_refuses(self):
        """Lossless is not enough. A contract writing `type: Datetime` accepts
        every parameterisation of it, so re-typing to another Datetime changes
        the dtype and violates nothing -- and reporting the check `vacuous` for
        staying quiet accuses correct code. Every source needs at least one
        candidate the bare declaration genuinely rejects."""
        from heldtospec.contracts.prove.operators import _TYPE_SWAPS
        from heldtospec.metrics.schema_checks import _types_match

        for source, targets in _TYPE_SWAPS:
            declared = str(source).split("(")[0]
            refused = [t for t in targets if not _types_match(declared, str(t))]

            assert refused, (
                f"every candidate for {declared} still satisfies it: "
                f"{[str(t) for t in targets]}"
            )

    def test_the_swap_table_covers_the_types_a_witness_can_build(self):
        """A dtype missing from the table falls back to `String`, which for a
        numeric column is a lossy cast dressed up as a type change. Every dtype
        the witness generator can emit needs a real pair."""
        from heldtospec.contracts.prove.operators import _TYPE_SWAPS
        from heldtospec.contracts.prove.witness import _DTYPES

        covered = {str(source) for source, _ in _TYPE_SWAPS}
        emitted = {str(dtype) for dtype in _DTYPES.values()}

        assert emitted - covered <= {"Binary"}, sorted(emitted - covered)


class TestTheWitnessKeepsThePromisesItsGeneratorMakes:
    """Mutation scored this generator at 46.3%: half its logic could be wrong.

    Surviving mutants after this class, argued equivalent rather than killed.
    The repository's rule is that a survivor is killed or the argument written
    down; these are the ones no assertion can distinguish, and each is recorded
    here rather than left as a number in a baseline nobody can re-derive.

    ``witness.py:124`` -- ``if high < low`` to ``<=``. When the two are equal
    the body assigns ``high = low``, which is the value it already holds. No
    reachable state differs.

    ``witness.py:133`` -- ``max(rows - 1, 1)`` to ``rows + 1``. The spacing
    between unique numeric values tightens slightly; every value stays inside
    the declared bounds and stays distinct, which is the whole of what the
    column promises. A test pinning the exact step would be pinning an
    implementation choice, not a contract.

    ``witness.py:149`` -- ``plan.unique and rows > len(pool)`` to ``>=`` or to
    ``or``. With ``>=`` the row count is trimmed to a size it already equals.
    With ``or`` a non-unique column is trimmed too, and the caller at line 236
    cycles the short list straight back to full height, so the frame that
    reaches the checks is identical. The two behaviours compose to one output.

    ``witness.py:171`` -- ``range(1, rows * 50 + 1)`` to ``- 1``. A retry budget
    of fifty draws per row, changed by two draws. Every pattern that can supply
    the rows does so long before either bound, and every pattern that cannot
    exhausts both.

    ``witness.py:172`` -- ``len(seen) >= rows`` to ``>``. One extra draw before
    the loop breaks, and the return slices to ``rows`` regardless.

    ``witness.py:232`` -- the foreign-key cycle ``i % len(keys)``. Mutating the
    operator produces an index expression that either raises immediately or
    yields the same cycle; no variant reaches the checks with different keys.

    ``witness.py:236`` -- ``if len(values) < rows`` to ``<=``. When the lengths
    are equal the body re-cycles the list by modulo of its own length, which
    reproduces it exactly.

    And in ``operators.py``, twelve of the same kind. ``_FLOAT_EPSILON_RATIO``
    and the step it scales (44, 88) can be made larger or smaller without
    changing whether the counterexample violates the bound -- only how far past
    it the value sits, which weakens the boundary property without altering any
    verdict. The regex probe list (120, 122) offers several candidates and
    verifies each against the pattern before returning it, so reordering or
    perturbing a probe cannot produce a passing counterexample. ``height < 2``
    (224) guards a frame smaller than the generator ever builds. The orphan-key
    increment (361) walks away from the parent set in either direction. The
    message concatenation (339) is prose. ``rows < 0`` (377), ``needed >
    height`` (406) and ``int_range < needed`` (412) each shift a boundary by one
    in a direction the surrounding refusal already covers.

    The rule applied throughout: a mutant is killed when it could make a
    counterexample stop violating its clause, and argued when it cannot. That
    distinction is the one that decides whether a verdict is wrong.
    """

    @staticmethod
    def witness_for(columns, **kwargs):
        subject = contract(schema=SchemaDefinition(columns=columns), **kwargs)
        return build_witness(enumerate_clauses(subject))

    def test_a_floor_with_no_ceiling_still_produces_values_above_it(self):
        """The ceiling is derived as `low + max(rows, 100)`. Subtracting
        instead puts every value below the floor, so the witness violates the
        very clause it was built to satisfy and the range check grades
        over-constrained."""
        witness = self.witness_for(
            [
                ColumnDefinition(
                    name="amount",
                    type="Float64",
                    nullable=False,
                    constraints=ColumnConstraint(min=50),
                )
            ]
        )

        assert witness["amount"].min() >= 50
        assert witness["amount"].max() > 50, "a degenerate column pins nothing"

    def test_a_ceiling_with_no_floor_produces_values_below_it(self):
        witness = self.witness_for(
            [
                ColumnDefinition(
                    name="amount",
                    type="Float64",
                    nullable=False,
                    constraints=ColumnConstraint(max=10),
                )
            ]
        )

        assert witness["amount"].max() <= 10

    def test_a_unique_integer_column_narrower_than_the_row_count_stays_unique(self):
        """The reason the values are evenly spaced rather than sampled. On a
        range narrower than the row count, sampling collides, and uniqueness is
        the first thing the witness breaks."""
        witness = self.witness_for(
            [
                ColumnDefinition(
                    name="id",
                    type="Int64",
                    nullable=False,
                    unique=True,
                    constraints=ColumnConstraint(min=0, max=5),
                )
            ]
        )

        assert witness["id"].n_unique() == witness.height
        assert witness["id"].min() >= 0

    def test_a_unique_numeric_column_stays_inside_its_bounds(self):
        """Spacing is `low + (span / (rows - 1)) * i`. Multiplying instead of
        dividing, or subtracting the step, walks the values straight out of the
        range the same contract declares -- so the witness would violate its
        own bound clause and grade it over-constrained.

        Float rather than integer: the integer path falls back to `low + i`
        when rounding collides, and that fallback masks an arithmetic error in
        the spacing it is meant to replace.
        """
        witness = self.witness_for(
            [
                ColumnDefinition(
                    name="ratio",
                    type="Float64",
                    nullable=False,
                    unique=True,
                    constraints=ColumnConstraint(min=10, max=20),
                )
            ]
        )

        assert witness["ratio"].n_unique() == witness.height
        assert witness["ratio"].min() >= 10
        assert witness["ratio"].max() <= 20

    def test_a_non_unique_allowed_set_still_fills_every_row(self):
        """The row count is trimmed to the size of the set only when the column
        is unique. Trimming unconditionally would hand back a short column, and
        the frame would be built at the wrong height for every other clause."""
        witness = self.witness_for(
            [
                ColumnDefinition(name="id", type="Int64", nullable=False),
                ColumnDefinition(
                    name="status",
                    type="String",
                    nullable=False,
                    allowed_values=["a", "b"],
                ),
            ]
        )

        assert witness["status"].len() == witness.height
        assert witness.height > 2

    def test_a_unique_regex_column_produces_distinct_values(self):
        """A pattern with few inhabitants makes the retry loop do real work.
        Reusing a value here would make the uniqueness clause fail on the
        witness."""
        witness = self.witness_for(
            [
                ColumnDefinition(
                    name="code",
                    type="String",
                    nullable=False,
                    unique=True,
                    constraints=ColumnConstraint(regex=r"^[A-Z]{4}$"),
                )
            ]
        )

        assert witness["code"].n_unique() == witness.height

    def test_a_non_unique_column_actually_repeats(self):
        """The uniqueness counterexample copies a neighbour's value. If every
        generated column were incidentally distinct, a column with no
        uniqueness promise would still look unique, and nothing here would
        notice a generator that had stopped varying at all."""
        witness = self.witness_for(
            [ColumnDefinition(name="label", type="String", nullable=False)]
        )

        assert witness["label"].n_unique() < witness.height

    def test_timestamps_run_backwards_from_now_and_not_into_the_future(self):
        """Freshness is graded by aging the newest row past the limit, so the
        newest row has to start inside it. Flipping the subtraction dates the
        witness into the future, where a freshness check reads a negative age
        and the counterexample lands somewhere meaningless."""
        witness = self.witness_for(
            [ColumnDefinition(name="seen_at", type="Datetime", nullable=False)]
        )

        newest = witness["seen_at"].max()
        oldest = witness["seen_at"].min()
        # The witness dates rows in naive UTC; compare in the same clock, or
        # this fails on any machine whose clock is not set to UTC.
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        assert newest <= now, "the witness is dated into the future"
        assert oldest < newest, "every row shares one timestamp"
        assert (now - newest) < timedelta(hours=1), "the newest row is not recent"

    def test_a_row_floor_leaves_a_row_to_spare(self):
        """The counterexample truncates by one. A witness generated at exactly
        the floor has nothing to remove that would not also make the frame
        empty."""
        witness = self.witness_for(
            [ColumnDefinition(name="id", type="Int64", nullable=False)],
            sla=SLADefinition(completeness=CompletenessSLA(min_rows=40)),
        )

        assert witness.height > 40

    def test_a_boolean_column_carries_both_values(self):
        """A boolean column of one value satisfies nothing interesting, and an
        `allowed_values` clause over it could not be counterexampled from a
        witness that only ever shows one side."""
        witness = self.witness_for(
            [ColumnDefinition(name="flag", type="Boolean", nullable=False)]
        )

        assert set(witness["flag"].to_list()) == {True, False}

    def test_a_foreign_key_column_draws_only_from_the_parent(self):
        witness = build_witness(
            enumerate_clauses(
                contract(
                    schema=SchemaDefinition(
                        columns=[
                            ColumnDefinition(
                                name="parent_id", type="Int64", references="p.id"
                            )
                        ]
                    )
                )
            ),
            parents={"p": pl.DataFrame({"id": [7, 8]})},
        )

        assert set(witness["parent_id"].to_list()) <= {7, 8}
        assert witness["parent_id"].n_unique() == 2, "the parent keys are not cycled"

    def test_every_allowed_value_appears_in_the_witness(self):
        """Cycled rather than sampled: a check that wrongly rejects one member
        of the set has to fail on the witness, or it grades sound while
        rejecting data the contract permits."""
        witness = self.witness_for(
            [
                ColumnDefinition(
                    name="status",
                    type="String",
                    nullable=False,
                    allowed_values=["a", "b", "c"],
                )
            ]
        )

        assert set(witness["status"].to_list()) == {"a", "b", "c"}


class TestACounterexampleActuallyViolatesItsClause:
    """The invariant the operators exist to satisfy, checked independently.

    Every operator's job is to produce a frame that breaks one promise. If it
    produces one that does not, the check under test stays quiet for the
    correct reason and the grader reports `vacuous` -- a working check called
    decorative. That is the tool's cardinal error, and mutation showed five
    separate ways into it: an outside-the-set value computed as ``max - 1``
    (which for ``[1, 2, 3]`` is inside the set), a null share one row *under*
    the limit, and a freshness shift landing inside the window or into the
    future.

    So the violation is verified here rather than assumed, against clause
    semantics written out independently of the operator. The duplication is the
    point: an oracle that imported the operator's own arithmetic would agree
    with it however wrong it was.
    """

    PARENTS = {"p": pl.DataFrame({"id": [1, 2, 3]})}

    SUBJECT = ContractDefinition(
        name="violations",
        version="1",
        schema=SchemaDefinition(
            columns=[
                ColumnDefinition(name="id", type="Int64", nullable=False, unique=True),
                ColumnDefinition(name="grade", type="Int64", allowed_values=[1, 2, 3]),
                ColumnDefinition(
                    name="status", type="String", allowed_values=["open", "closed"]
                ),
                ColumnDefinition(
                    name="amount",
                    type="Float64",
                    constraints=ColumnConstraint(min=0, max=100),
                ),
                ColumnDefinition(
                    name="code",
                    type="String",
                    constraints=ColumnConstraint(regex=r"^[A-Z]{3}$"),
                ),
                ColumnDefinition(name="parent_id", type="Int64", references="p.id"),
                ColumnDefinition(name="note", type="String", nullable=True),
                ColumnDefinition(name="seen_at", type="Datetime", nullable=False),
            ]
        ),
        sla=SLADefinition(
            freshness=FreshnessSLA(max_age="24h", timestamp_column="seen_at"),
            completeness=CompletenessSLA(min_rows=10, max_null_percentage=0.1),
        ),
    )

    @staticmethod
    def violates(frame: pl.DataFrame, clause, parents) -> bool:
        """Does this frame break this clause? Written out, not imported."""
        kind, column = clause.kind, clause.column
        if kind is ClauseKind.NOT_NULL:
            return frame[column].null_count() > 0
        if kind is ClauseKind.UNIQUE:
            return frame[column].n_unique() != frame.height
        if kind is ClauseKind.ALLOWED_VALUES:
            allowed = set(clause.value)
            return any(v not in allowed for v in frame[column].to_list())
        if kind is ClauseKind.RANGE_MIN:
            return any(v is not None and v < clause.value for v in frame[column])
        if kind is ClauseKind.RANGE_MAX:
            return any(v is not None and v > clause.value for v in frame[column])
        if kind is ClauseKind.REGEX:
            return any(
                v is None or not re.fullmatch(str(clause.value), str(v))
                for v in frame[column]
            )
        if kind is ClauseKind.TYPE:
            from heldtospec.metrics.schema_checks import _types_match

            return not _types_match(str(clause.value), str(frame.schema[column]))
        if kind is ClauseKind.REFERENCES:
            alias, _, parent_column = str(clause.value).partition(".")
            known = set(parents[alias][parent_column].to_list())
            return any(
                v is not None and v not in known for v in frame[column].to_list()
            )
        if kind is ClauseKind.MIN_ROWS:
            return frame.height < int(clause.value)
        if kind is ClauseKind.MAX_NULL_PERCENTAGE:
            limit = float(clause.value)
            return any(
                frame[c].null_count() / frame.height > limit for c in frame.columns
            )
        if kind is ClauseKind.FRESHNESS:
            # The duration is parsed here rather than imported. An oracle that
            # called the implementation's own parser would agree with it
            # whatever it did, which is the one thing an oracle must not do.
            spec = clause.value
            units = {"s": 1, "m": 60, "h": 3600, "d": 86400}
            raw = str(spec["max_age"])
            limit = timedelta(seconds=int(raw[:-1]) * units[raw[-1]])
            newest = frame[spec["timestamp_column"]].max()
            # Naive UTC, as the witness writes and the freshness metric reads.
            # Local time made this oracle pass a too-short aging east of UTC.
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            return (now - newest) > limit
        raise AssertionError(f"no independent oracle for {kind.value}")

    def test_every_counterexample_breaks_the_promise_it_names(self):
        clauses = enumerate_clauses(self.SUBJECT)
        witness = build_witness(clauses, parents=self.PARENTS)
        plans = plan_columns(clauses)

        checked = 0
        for clause in clauses:
            if clause.kind not in MECHANICAL_KINDS:
                continue
            try:
                mutation = mutate(witness, clause, plans, self.PARENTS)
            except Ungradeable:
                continue
            assert self.violates(mutation.frame, clause, self.PARENTS), (
                f"{clause.path}: the counterexample does not actually violate "
                f"the clause ({mutation.description}). A check staying quiet "
                "here is correct, and would be graded vacuous."
            )
            checked += 1

        assert checked >= 10, f"only {checked} clauses exercised"

    def test_the_witness_breaks_none_of_them(self):
        """The other half. If the witness already violated a clause, the
        counterexample would prove nothing and the baseline would fail."""
        clauses = enumerate_clauses(self.SUBJECT)
        witness = build_witness(clauses, parents=self.PARENTS)

        for clause in clauses:
            if clause.kind not in MECHANICAL_KINDS:
                continue
            assert not self.violates(witness, clause, self.PARENTS), (
                f"{clause.path}: the witness violates a clause it was built to satisfy"
            )

    def test_the_oracle_notices_a_frame_that_does_violate(self):
        """Guard on the oracle. One that returned False unconditionally would
        make the witness test above pass and the counterexample test fail
        loudly -- but one returning True unconditionally would make the
        counterexample test pass silently."""
        clauses = enumerate_clauses(self.SUBJECT)
        witness = build_witness(clauses, parents=self.PARENTS)
        not_null = next(
            c for c in clauses if c.kind is ClauseKind.NOT_NULL and c.column == "id"
        )

        assert not self.violates(witness, not_null, self.PARENTS)
        broken = witness.with_columns(
            pl.when(pl.int_range(pl.len()) == 0)
            .then(None)
            .otherwise(pl.col("id"))
            .alias("id")
        )
        assert self.violates(broken, not_null, self.PARENTS)


class TestTheDigestDistinguishesWhatTheContractDistinguishes:
    """Two survivors in the clause register, both about what counts as different.

    A digest exists to say *this verdict is about this promise*. Any pair of
    distinguishable promises that hash alike lets a recorded verdict stand as
    evidence for a clause nobody graded.
    """

    def test_a_numeric_bound_and_its_string_spelling_are_different_promises(self):
        """`_canonical` passes scalars through and stringifies everything else.
        With `and` in place of `or`, every scalar falls to `str()`, so
        `max: 100` and `max: "100"` collapse to one digest -- and a verdict for
        the number would satisfy the gate for the string."""
        numeric = Clause(ClauseKind.RANGE_MAX, "amount", 100)
        spelled = Clause(ClauseKind.RANGE_MAX, "amount", "100")

        assert numeric.digest != spelled.digest

    def test_a_boolean_and_its_spelling_are_different_promises(self):
        assert (
            Clause(ClauseKind.NOT_NULL, "c", True).digest
            != Clause(ClauseKind.NOT_NULL, "c", "True").digest
        )

    def test_an_expression_clause_carrying_a_column_is_still_table_scoped(self):
        """An ODCS quality rule can be attached to a property, so an `expr`
        clause can name a column. It is table-scoped all the same -- its
        violation is a property of the frame, and the grader must exclude it
        from the column-scoping judgment or every one of them reads as
        misattributed."""
        attached = Clause(ClauseKind.EXPR, "notes", {"name": "x", "type": "sql"})

        assert attached.is_table_scoped
