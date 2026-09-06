"""Every enforceable promise a contract makes, enumerated before anything compiles it.

A contract is a document; a check is an artifact. Between them sits a question
the codebase had no name for: *which* promises became artifacts, and which ones
were read, understood, and dropped. `contract_to_checks` answered it by
returning a list of checks, which records the promises that survived and says
nothing at all about the ones that did not -- so a foreign key declared in the
contract, rendered into the published documentation as a guarantee, and
enforceable by a metric already in the package, compiled to nothing and left no
trace of having been considered.

Enumerating first separates the two questions. `enumerate_clauses` reads the
contract and lists what it promised. The mapper then answers, per clause,
whether it could build an artifact. A clause with no artifact is a finding
rather than a silence, which is the whole difference between a survey and a
list.

Each clause carries a stable `path` -- `orders.customer_id/references` -- and a
`digest` over its canonical form. The digest is what makes a recorded verdict
falsifiable later: a verdict pinned to a digest that no longer matches the
clause is stale, which is a third state, distinct from both ungraded and
graded-and-bad.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from typing import Any

from heldtospec.contracts.models import ContractDefinition

#: The synthetic column name used in a clause path for a promise about the
#: whole table rather than one column. Chosen to be unusable as a real column
#: name so a table clause can never collide with a column one.
TABLE = "<table>"


class ClauseKind(str, Enum):
    """The kinds of promise a contract can make.

    Split finer than the checks they compile to, because the check is not the
    promise. `min` and `max` on one column produce a single `value_range`
    check, but they are two promises with two counterexamples -- one below the
    floor, one above the ceiling -- and a check that catches only one of them
    is half a check. Treating them as one clause would report that half as
    whole.
    """

    NOT_NULL = "not_null"
    UNIQUE = "unique"
    ALLOWED_VALUES = "allowed_values"
    RANGE_MIN = "range_min"
    RANGE_MAX = "range_max"
    REGEX = "regex"
    TYPE = "type"
    REFERENCES = "references"
    FRESHNESS = "freshness"
    MIN_ROWS = "min_rows"
    MAX_NULL_PERCENTAGE = "max_null_percentage"
    EXPR = "expr"
    MIN_VALIDITY = "min_validity"
    INERT_CHECK = "inert_check"


#: Clause kinds for which a mechanical counterexample operator exists. Kinds
#: outside this set are reported `ungradeable` rather than sound -- the grader
#: has nothing to mutate, and saying so is the point.
MECHANICAL_KINDS: frozenset[ClauseKind] = frozenset(
    {
        ClauseKind.NOT_NULL,
        ClauseKind.UNIQUE,
        ClauseKind.ALLOWED_VALUES,
        ClauseKind.RANGE_MIN,
        ClauseKind.RANGE_MAX,
        ClauseKind.REGEX,
        ClauseKind.TYPE,
        ClauseKind.REFERENCES,
        ClauseKind.FRESHNESS,
        ClauseKind.MIN_ROWS,
        ClauseKind.MAX_NULL_PERCENTAGE,
    }
)

#: Clauses whose violation is a property of the whole table, not of one column.
#: The grader excludes these from the column-scoping judgment that produces
#: `misattributed`: a cell-level mutation legitimately moves every table-level
#: aggregate, so a row-count check firing on a mutated column is correct
#: behaviour, not a misattribution.
TABLE_SCOPED_KINDS: frozenset[ClauseKind] = frozenset(
    {
        ClauseKind.MIN_ROWS,
        ClauseKind.MAX_NULL_PERCENTAGE,
        ClauseKind.FRESHNESS,
        ClauseKind.EXPR,
        ClauseKind.TYPE,
        ClauseKind.MIN_VALIDITY,
        ClauseKind.INERT_CHECK,
    }
)


def _canonical(value: Any) -> Any:
    """A JSON-stable form of a declared value.

    Sets and tuples both reach here from list-valued contract fields, and both
    would otherwise serialise in whatever order they happened to hold -- which
    would move the digest without the contract having changed, and report every
    verdict stale on the next run.
    """
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _canonical(value[k]) for k in sorted(value, key=str)}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


@dataclass(frozen=True)
class Clause:
    """One enforceable promise, with the identity a recorded verdict pins to."""

    kind: ClauseKind
    column: str | None
    value: Any
    #: The reason this clause is deliberately undefended, if the contract says
    #: so. Declared, never inferred: no artifact can tell you that a promise is
    #: intentionally unprotected, which is why this is the one field on the
    #: whole axis that has to be written by a person.
    accepted: str | None = None

    @property
    def path(self) -> str:
        """A stable, readable identity: `orders.customer_id/references`."""
        return f"{self.column or TABLE}/{self.kind.value}"

    @property
    def is_mechanical(self) -> bool:
        return self.kind in MECHANICAL_KINDS

    @property
    def is_table_scoped(self) -> bool:
        return self.kind in TABLE_SCOPED_KINDS or self.column is None

    @property
    def digest(self) -> str:
        """SHA-256 over the clause's canonical form.

        `accepted` is deliberately excluded. Writing down why a clause is
        undefended does not change what the clause promises, and folding the
        reason into the identity would report every verdict stale the moment
        someone documented one.
        """
        payload = json.dumps(
            {
                "kind": self.kind.value,
                "column": self.column,
                "value": _canonical(self.value),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _column_clauses(column: Any) -> list[Clause]:
    accepted = column.accepted or {}

    def reason(kind: ClauseKind) -> str | None:
        return accepted.get(kind.value)

    clauses: list[Clause] = [
        Clause(ClauseKind.TYPE, column.name, column.type, reason(ClauseKind.TYPE))
    ]

    if not column.nullable:
        clauses.append(
            Clause(ClauseKind.NOT_NULL, column.name, True, reason(ClauseKind.NOT_NULL))
        )
    if column.unique:
        clauses.append(
            Clause(ClauseKind.UNIQUE, column.name, True, reason(ClauseKind.UNIQUE))
        )
    if column.allowed_values:
        clauses.append(
            Clause(
                ClauseKind.ALLOWED_VALUES,
                column.name,
                list(column.allowed_values),
                reason(ClauseKind.ALLOWED_VALUES),
            )
        )
    if column.references:
        clauses.append(
            Clause(
                ClauseKind.REFERENCES,
                column.name,
                column.references,
                reason(ClauseKind.REFERENCES),
            )
        )

    constraints = column.constraints
    if constraints is not None:
        listed = constraints if isinstance(constraints, list) else [constraints]
        for constraint in listed:
            if constraint.min is not None:
                clauses.append(
                    Clause(
                        ClauseKind.RANGE_MIN,
                        column.name,
                        constraint.min,
                        reason(ClauseKind.RANGE_MIN),
                    )
                )
            if constraint.max is not None:
                clauses.append(
                    Clause(
                        ClauseKind.RANGE_MAX,
                        column.name,
                        constraint.max,
                        reason(ClauseKind.RANGE_MAX),
                    )
                )
            if constraint.regex:
                clauses.append(
                    Clause(
                        ClauseKind.REGEX,
                        column.name,
                        constraint.regex,
                        reason(ClauseKind.REGEX),
                    )
                )
    return clauses


def enumerate_clauses(contract: ContractDefinition) -> list[Clause]:
    """Every enforceable promise in the contract, in a stable order.

    Stable because the register is diffed: a run that reordered clauses would
    report movement the contract did not make, and a register that cries wolf
    is one nobody reads.
    """
    clauses: list[Clause] = []

    for column in contract.data_schema.columns:
        clauses.extend(_column_clauses(column))

    sla = contract.sla
    if sla is not None:
        accepted = sla.accepted or {}
        if sla.freshness is not None:
            clauses.append(
                Clause(
                    ClauseKind.FRESHNESS,
                    None,
                    {
                        "max_age": sla.freshness.max_age,
                        "timestamp_column": sla.freshness.timestamp_column,
                    },
                    accepted.get(ClauseKind.FRESHNESS.value),
                )
            )
        if sla.completeness is not None:
            if sla.completeness.min_rows is not None:
                clauses.append(
                    Clause(
                        ClauseKind.MIN_ROWS,
                        None,
                        sla.completeness.min_rows,
                        accepted.get(ClauseKind.MIN_ROWS.value),
                    )
                )
            if sla.completeness.max_null_percentage is not None:
                clauses.append(
                    Clause(
                        ClauseKind.MAX_NULL_PERCENTAGE,
                        None,
                        sla.completeness.max_null_percentage,
                        accepted.get(ClauseKind.MAX_NULL_PERCENTAGE.value),
                    )
                )
        if sla.quality is not None and sla.quality.min_validity is not None:
            clauses.append(
                Clause(
                    ClauseKind.MIN_VALIDITY,
                    None,
                    sla.quality.min_validity,
                    accepted.get(ClauseKind.MIN_VALIDITY.value),
                )
            )

    for check in contract.checks:
        # A named check is a promise whether or not it is expressible. One with
        # an `expr` compiles; one with only a `metric` name states no condition
        # and so cannot fail; one with neither does nothing. All three are
        # enumerated, because a promise that cannot be kept is exactly the kind
        # the register exists to surface.
        if check.expr:
            kind = ClauseKind.EXPR
            value: Any = {"name": check.name, "expr": check.expr}
        else:
            kind = ClauseKind.INERT_CHECK
            value = {"name": check.name, "metric": check.metric}
        clauses.append(Clause(kind, None, value, check.accepted))

    return clauses
