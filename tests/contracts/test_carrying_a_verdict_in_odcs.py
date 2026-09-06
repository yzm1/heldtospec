"""Recording soundness in ODCS, and reading ODCS promises back out.

The register rides in `customProperties` because inventing a rival contract
format would make this tool one more thing to be locked into -- in a market
that has just consolidated under one vendor and is nervous about exactly that.
ODCS is Linux Foundation governed and is what survived the standards
shake-out, so extending it is the move that lets a competitor implement the
same field rather than a competing one.

ODCS also supplies the half of `answered_by` that a contract file alone cannot:
whether the *store* keeps a promise is a property of where the data lives, and
`servers[].type` is the only place that is written down.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from heldtospec.contracts.clauses import Clause, ClauseKind
from heldtospec.contracts.prove.odcs import (
    annotate,
    answered_by,
    clauses_from_odcs,
    server_types,
)


def odcs(**kwargs):
    base = {
        "apiVersion": "v3.1.0",
        "kind": "DataContract",
        "id": "orders",
        "servers": [],
        "schema": [],
    }
    base.update(kwargs)
    return base


class TestWhoKeepsThePromise:
    def test_a_database_keeps_its_own_column_constraints(self):
        """A `required` property against Postgres is enforced by the column
        definition. Running a check for it is work the store already did."""
        clause = Clause(ClauseKind.NOT_NULL, "id", True)

        assert answered_by(clause, {"postgres"}) == "type"

    def test_a_bucket_keeps_nothing(self):
        """The same clause, against an S3 drop, is a hope. Nothing rejects a
        file whose column is null -- which is why the kind has to be computed
        from the deployment rather than from the clause."""
        clause = Clause(ClauseKind.NOT_NULL, "id", True)

        assert answered_by(clause, {"s3"}) == "checker"

    def test_one_bucket_among_databases_decides_the_answer(self):
        """The mixed deployment is the one where the promise is not kept, and
        that is the one the answer has to describe. Averaging over servers
        would report the promise enforced everywhere it happens to be easy."""
        clause = Clause(ClauseKind.NOT_NULL, "id", True)

        assert answered_by(clause, {"postgres", "snowflake", "s3"}) == "checker"

    def test_a_contract_with_no_servers_gets_no_benefit_of_the_doubt(self):
        assert answered_by(Clause(ClauseKind.TYPE, "id", "int"), set()) == "checker"

    @pytest.mark.parametrize("kind", [ClauseKind.RANGE_MAX, ClauseKind.REGEX])
    def test_a_database_is_not_credited_with_checks_nobody_declared(self, kind):
        """A CHECK constraint could hold a range or a pattern, but ODCS does
        not record whether one exists. Assuming it does would credit the store
        with protection nothing has verified."""
        assert answered_by(Clause(kind, "amount", 100), {"postgres"}) == "checker"

    def test_an_sla_is_runtime_wherever_it_lives(self):
        """No schema rejects data for arriving late. It can only be noticed
        after the fact."""
        clause = Clause(ClauseKind.FRESHNESS, None, {"max_age": "24h"})

        assert answered_by(clause, {"postgres"}) == "runtime"

    def test_an_accepted_promise_stays_accepted(self):
        clause = Clause(ClauseKind.NOT_NULL, "id", True, "legacy feed, known dirty")

        assert answered_by(clause, {"postgres"}) == "accepted"

    def test_server_types_are_read_case_insensitively(self):
        assert server_types(odcs(servers=[{"type": "Postgres"}])) == {"postgres"}


class TestReadingAnOdcsContract:
    CONTRACT = odcs(
        servers=[{"server": "prod", "type": "postgres"}],
        schema=[
            {
                "name": "orders",
                "properties": [
                    {
                        "name": "order_id",
                        "logicalType": "integer",
                        "required": True,
                        "unique": True,
                    },
                    {
                        "name": "status",
                        "logicalType": "string",
                        "quality": [{"type": "library", "metric": "invalidValues"}],
                    },
                    {
                        "name": "notes",
                        "logicalType": "string",
                        "quality": [
                            {
                                "type": "sql",
                                "name": "notes_are_sensible",
                                "query": "select count(*) from x",
                            }
                        ],
                    },
                ],
                "quality": [{"type": "library", "metric": "rowCount"}],
            }
        ],
    )

    def test_properties_become_promises(self):
        paths = {c.path for c in clauses_from_odcs(self.CONTRACT)}

        assert {"order_id/type", "order_id/not_null", "order_id/unique"} <= paths

    def test_a_library_metric_becomes_the_promise_it_measures(self):
        paths = {c.path for c in clauses_from_odcs(self.CONTRACT)}

        assert "status/allowed_values" in paths
        assert "<table>/min_rows" in paths

    def test_a_hand_written_sql_rule_stays_in_the_denominator(self):
        """A contract full of custom SQL must not look fully covered by virtue
        of the tool being unable to look at it. The rule is enumerated so it
        grades as ungradeable rather than vanishing."""
        clauses = clauses_from_odcs(self.CONTRACT)
        expressions = [c for c in clauses if c.kind is ClauseKind.EXPR]

        assert len(expressions) == 1
        assert expressions[0].column == "notes"

    def test_an_accepted_reason_is_read_from_custom_properties(self):
        contract = odcs(
            schema=[
                {
                    "name": "orders",
                    "properties": [
                        {
                            "name": "legacy_id",
                            "logicalType": "string",
                            "required": True,
                            "customProperties": [
                                {
                                    "property": "accepted",
                                    "value": {"not_null": "upstream sends blanks"},
                                }
                            ],
                        }
                    ],
                }
            ]
        )

        clause = next(
            c for c in clauses_from_odcs(contract) if c.kind is ClauseKind.NOT_NULL
        )

        assert clause.accepted == "upstream sends blanks"


@dataclass
class _Verdict:
    clause: str
    column: str | None
    answered_by: str
    verdict: str
    clause_digest: str
    detail: str


@dataclass
class _Result:
    verdicts: list
    actionable: list


class TestWritingTheVerdictBack:
    RESULT = _Result(
        verdicts=[
            _Verdict(
                "order_id/not_null", "order_id", "type", "sound", "sha256:aa", "ok"
            )
        ],
        actionable=[],
    )

    def test_the_verdict_lands_on_the_property_it_describes(self):
        contract = odcs(
            schema=[
                {
                    "name": "orders",
                    "properties": [{"name": "order_id", "logicalType": "integer"}],
                }
            ]
        )

        annotated = annotate(contract, self.RESULT, engine="heldtospec 0.3.0")
        entries = annotated["schema"][0]["properties"][0]["customProperties"]

        assert [e["property"] for e in entries] == ["soundness"]
        assert entries[0]["value"]["clause_digest"] == "sha256:aa"

    def test_existing_custom_properties_survive(self):
        """Annotating a contract must not quietly discard whatever else the
        author put there."""
        contract = odcs(
            schema=[
                {
                    "name": "orders",
                    "properties": [
                        {
                            "name": "order_id",
                            "customProperties": [
                                {"property": "owner", "value": "data-platform"}
                            ],
                        }
                    ],
                }
            ]
        )

        annotated = annotate(contract, self.RESULT, engine="t")
        entries = annotated["schema"][0]["properties"][0]["customProperties"]

        assert {e["property"] for e in entries} == {"owner", "soundness"}

    def test_re_annotating_converges_rather_than_accreting(self):
        """Run twice, the record must be the same size. A register that grows
        on every regeneration stops being readable long before it stops being
        correct."""
        contract = odcs(
            schema=[{"name": "orders", "properties": [{"name": "order_id"}]}]
        )

        once = annotate(contract, self.RESULT, engine="t")
        twice = annotate(once, self.RESULT, engine="t")

        assert once == twice

    def test_the_input_contract_is_not_mutated(self):
        contract = odcs(
            schema=[{"name": "orders", "properties": [{"name": "order_id"}]}]
        )

        annotate(contract, self.RESULT, engine="t")

        assert "customProperties" not in contract["schema"][0]["properties"][0]

    def test_the_summary_says_what_the_number_is_not(self):
        """An upper bound on decoration, never a lower bound on protection.
        Shipping it without that sentence is how the first over-claim gets the
        tool discredited."""
        annotated = annotate(odcs(), self.RESULT, engine="t")
        summary = next(
            e
            for e in annotated["customProperties"]
            if e["property"] == "soundnessSummary"
        )

        assert "upper bound" in summary["description"]


class TestReadingAnOdcsRulePreciselyEnough:
    """Mutants that survived the tests above, each a real reading of a contract.

    Six of them were boolean connectives in the ODCS reader -- the kind of
    change that does not crash and does not look wrong, and quietly parses
    somebody's contract into different promises than it states.
    """

    def test_a_property_declaring_only_a_logical_type_keeps_it(self):
        """`logicalType or physicalType` picks whichever is present. With
        `and`, a property carrying only one of them yields None, and the type
        promise is recorded as a clause about nothing."""
        contract = odcs(
            schema=[
                {
                    "name": "orders",
                    "properties": [{"name": "id", "logicalType": "integer"}],
                }
            ]
        )

        clause = next(
            c for c in clauses_from_odcs(contract) if c.kind is ClauseKind.TYPE
        )

        assert clause.value == "integer"

    def test_a_physical_type_is_used_when_there_is_no_logical_one(self):
        contract = odcs(
            schema=[
                {
                    "name": "orders",
                    "properties": [{"name": "id", "physicalType": "bigint"}],
                }
            ]
        )

        clause = next(
            c for c in clauses_from_odcs(contract) if c.kind is ClauseKind.TYPE
        )

        assert clause.value == "bigint"

    def test_only_a_property_named_accepted_supplies_reasons(self):
        """The reader matches on the property name *and* a dict value. Matching
        on either would let any custom property whose value happens to be an
        object silence a clause -- an owner block, a lineage record, anything."""
        contract = odcs(
            schema=[
                {
                    "name": "orders",
                    "properties": [
                        {
                            "name": "id",
                            "logicalType": "integer",
                            "required": True,
                            "customProperties": [
                                {
                                    "property": "owner",
                                    "value": {"not_null": "not a reason"},
                                }
                            ],
                        }
                    ],
                }
            ]
        )

        clause = next(
            c for c in clauses_from_odcs(contract) if c.kind is ClauseKind.NOT_NULL
        )

        assert clause.accepted is None, (
            "a custom property that is not `accepted` silenced a clause"
        )

    def test_the_deprecated_rule_key_is_still_read(self):
        """v3.1.0 deprecates `rule` in favour of `metric`, and contracts
        written against 3.0 are still in circulation. Reading only one of them
        drops every promise the other spells."""
        contract = odcs(
            schema=[
                {
                    "name": "orders",
                    "properties": [
                        {
                            "name": "status",
                            "logicalType": "string",
                            "quality": [{"type": "library", "rule": "nullValues"}],
                        }
                    ],
                }
            ]
        )

        paths = {c.path for c in clauses_from_odcs(contract)}

        assert "status/not_null" in paths

    def test_a_library_rule_naming_an_unknown_metric_stays_in_the_denominator(self):
        """`kind is None or type != library` catches both ways a rule can be
        ungradeable. With `and`, a library rule naming a metric we do not
        implement matches neither branch and vanishes -- so a contract full of
        them would report as fully covered."""
        contract = odcs(
            schema=[
                {
                    "name": "orders",
                    "properties": [
                        {
                            "name": "status",
                            "logicalType": "string",
                            "quality": [{"type": "library", "metric": "somethingNew"}],
                        }
                    ],
                }
            ]
        )

        clauses = clauses_from_odcs(contract)

        assert any(c.kind is ClauseKind.EXPR for c in clauses), (
            "an unrecognised library metric disappeared instead of being "
            "recorded as ungradeable"
        )

    def test_an_unnamed_rule_falls_back_to_its_metric_name(self):
        contract = odcs(
            schema=[
                {
                    "name": "orders",
                    "properties": [
                        {
                            "name": "notes",
                            "logicalType": "string",
                            "quality": [{"type": "sql", "query": "select 1"}],
                        }
                    ],
                }
            ]
        )

        expr = next(c for c in clauses_from_odcs(contract) if c.kind is ClauseKind.EXPR)

        assert expr.value["type"] == "sql"
        assert expr.value["name"] is not None
