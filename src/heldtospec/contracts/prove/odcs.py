"""Carry the soundness register in ODCS, rather than inventing a format for it.

ODCS v3.1.0 is the vendor-neutral data contract standard under the Linux
Foundation's Bitol project, and it is what survived the standards shake-out:
the older Data Contract Specification is deprecated in its favour. A rival
format would make HeldToSpec one more thing to be locked into, in a market that
has just consolidated and is nervous about exactly that -- so the verdict rides
in `customProperties`, which the standard provides for precisely this, and the
extension goes upstream as an RFC once there is an implementation and a
measured rate behind it.

The other thing ODCS supplies is the missing half of `answered_by: type`. A
promise that the *store* enforces needs no check at run time -- but whether the
store can enforce it is a property of where the data lives, not of the clause.
The same `nullable: false` is a column constraint against Postgres and a hope
against a CSV dropped in a bucket. ODCS models servers and gives each a `type`,
which is the only place that distinction is written down.
"""

from __future__ import annotations

from typing import Any

from heldtospec.contracts.clauses import Clause, ClauseKind

#: ODCS server types that can enforce a declaration in their own schema, so a
#: `nullable` or a column type is kept by the store rather than by anything
#: HeldToSpec runs. Taken from the `servers[].type` enum in the v3.1.0 spec.
DATABASE_SERVERS = frozenset(
    {
        "athena",
        "bigquery",
        "clickhouse",
        "cloudsql",
        "databricks",
        "db2",
        "denodo",
        "dremio",
        "duckdb",
        "hive",
        "impala",
        "informix",
        "mysql",
        "oracle",
        "postgres",
        "postgresql",
        "presto",
        "redshift",
        "snowflake",
        "sqlserver",
        "synapse",
        "trino",
        "vertica",
        "zen",
    }
)

#: File and object stores, plus streams. Nothing here enforces a declared type
#: on write, so a type promise against one of these is answered by a checker or
#: by nothing -- never by the store.
FILE_SERVERS = frozenset(
    {"azure", "glue", "kinesis", "local", "pubsub", "s3", "sftp", "kafka", "api"}
)

#: Clause kinds a database schema can hold. A range or a regex is not among
#: them by default: a CHECK constraint could express either, but ODCS does not
#: record whether one exists, and assuming it does would credit the store with
#: protection nobody has verified.
STORE_ENFORCEABLE = frozenset({ClauseKind.NOT_NULL, ClauseKind.TYPE, ClauseKind.UNIQUE})

#: ODCS `type: library` metrics, and the promise each one makes. `rule` is
#: deprecated in favour of `metric` in v3.1.0; both are read, because contracts
#: written against 3.0 are still in circulation.
LIBRARY_METRICS: dict[str, ClauseKind] = {
    "nullvalues": ClauseKind.NOT_NULL,
    "missingvalues": ClauseKind.MAX_NULL_PERCENTAGE,
    "invalidvalues": ClauseKind.ALLOWED_VALUES,
    "duplicatevalues": ClauseKind.UNIQUE,
    "rowcount": ClauseKind.MIN_ROWS,
}


def server_types(odcs: dict[str, Any]) -> set[str]:
    return {
        str(server.get("type", "")).strip().lower()
        for server in odcs.get("servers", []) or []
    }


def answered_by(clause: Clause, servers: set[str]) -> str:
    """Which kind of artifact keeps this promise, given where the data lives.

    Computed, not asked for. Four of the five kinds are observable -- the
    server type says whether the store can enforce a declaration, and the
    compiler says whether a check was built -- and asking an author to restate
    what the tool can already see is a tax that gets paid in wrong answers.
    Only `accepted` is declared, because whether a promise is *deliberately*
    unprotected is not observable from anything.

    A contract with no servers, or with a mix, does not get the benefit of the
    doubt: `type` is claimed only when every server named can enforce it. One
    S3 drop among four Postgres instances is the deployment where the promise
    is not kept, and that is the one the answer has to describe.
    """
    if clause.accepted:
        return "accepted"
    # `<=` rather than `<`: a deployment whose server set happens to equal the
    # full enumeration is still all-database. Mutating it to a proper subset
    # survives because no real contract lists all twenty-four types, which is
    # the argument for leaving that mutant rather than contriving a fixture
    # with every server in the standard.
    if servers and servers <= DATABASE_SERVERS and clause.kind in STORE_ENFORCEABLE:
        return "type"
    if clause.kind in {
        ClauseKind.FRESHNESS,
        ClauseKind.MIN_ROWS,
        ClauseKind.MAX_NULL_PERCENTAGE,
    }:
        return "runtime"
    return "checker"


def clauses_from_odcs(odcs: dict[str, Any]) -> list[Clause]:
    """Read an ODCS contract's promises: schema properties and quality rules.

    Quality rules of `type` other than `library` -- `sql`, `text`, `custom` --
    are enumerated too, and will grade as ungradeable. Leaving them out would
    make a contract full of hand-written SQL look fully covered by virtue of
    the tool being unable to look at it.
    """
    clauses: list[Clause] = []

    for obj in odcs.get("schema", []) or []:
        for prop in obj.get("properties", []) or []:
            name = prop.get("name")
            if not name:
                continue
            accepted = _accepted_from(prop.get("customProperties"))
            if prop.get("logicalType") or prop.get("physicalType"):
                clauses.append(
                    Clause(
                        ClauseKind.TYPE,
                        name,
                        prop.get("logicalType") or prop.get("physicalType"),
                        accepted.get("type"),
                    )
                )
            if prop.get("required"):
                clauses.append(
                    Clause(ClauseKind.NOT_NULL, name, True, accepted.get("not_null"))
                )
            if prop.get("unique"):
                clauses.append(
                    Clause(ClauseKind.UNIQUE, name, True, accepted.get("unique"))
                )
            clauses.extend(_quality_clauses(prop.get("quality"), name, accepted))
        clauses.extend(_quality_clauses(obj.get("quality"), None, {}))

    return clauses


def _accepted_from(custom: Any) -> dict[str, str]:
    for entry in custom or []:
        if entry.get("property") == "accepted" and isinstance(entry.get("value"), dict):
            return {str(k): str(v) for k, v in entry["value"].items()}
    return {}


def _quality_clauses(
    quality: Any, column: str | None, accepted: dict[str, str]
) -> list[Clause]:
    clauses: list[Clause] = []
    for rule in quality or []:
        kind_name = str(rule.get("metric") or rule.get("rule") or "").strip().lower()
        kind = LIBRARY_METRICS.get(kind_name)
        rule_type = str(rule.get("type", "library")).strip().lower()
        if kind is None or rule_type != "library":
            # A promise the tool cannot mutate is still a promise. Recording it
            # as an expression clause keeps it in the denominator, so coverage
            # is not flattered by the checks nobody can grade.
            clauses.append(
                Clause(
                    ClauseKind.EXPR,
                    column,
                    {"name": rule.get("name") or kind_name, "type": rule_type},
                    accepted.get("expr"),
                )
            )
            continue
        clauses.append(Clause(kind, column, True, accepted.get(kind.value)))
    return clauses


def soundness_property(verdict: Any, *, engine: str) -> dict[str, Any]:
    """One `customProperties` entry recording what a promise's check is worth.

    The clause digest is what makes the record falsifiable later. A verdict
    pinned to a digest that no longer matches the clause is not wrong, it is
    about a different promise -- which is a third state, and the reason a gate
    can tell "nobody has graded this" from "this was graded and it is fine".
    """
    return {
        "property": "soundness",
        "description": (
            "Whether this promise's check would fail if the promise were "
            "broken, established by running the check against a seeded "
            "violation."
        ),
        "value": {
            "clause": verdict.clause,
            "answered_by": verdict.answered_by,
            "verdict": verdict.verdict,
            "engine": engine,
            "clause_digest": verdict.clause_digest,
            "detail": verdict.detail,
        },
    }


def annotate(odcs: dict[str, Any], result: Any, *, engine: str) -> dict[str, Any]:
    """Return the contract with a soundness record on every graded promise.

    Non-destructive: existing `customProperties` are kept and a prior soundness
    entry is replaced rather than duplicated, so re-running the grader against
    an annotated contract converges instead of accreting.
    """
    import copy

    annotated = copy.deepcopy(odcs)
    servers = server_types(annotated)
    by_column: dict[str | None, list[Any]] = {}
    for verdict in result.verdicts:
        by_column.setdefault(verdict.column, []).append(verdict)

    for obj in annotated.get("schema", []) or []:
        for prop in obj.get("properties", []) or []:
            verdicts = by_column.get(prop.get("name"))
            if not verdicts:
                continue
            existing = [
                entry
                for entry in (prop.get("customProperties") or [])
                if entry.get("property") != "soundness"
            ]
            prop["customProperties"] = existing + [
                soundness_property(v, engine=engine) for v in verdicts
            ]

    annotated.setdefault("customProperties", [])
    annotated["customProperties"] = [
        entry
        for entry in annotated["customProperties"]
        if entry.get("property") != "soundnessSummary"
    ] + [
        {
            "property": "soundnessSummary",
            "description": (
                "At least this many promises are undefended. An upper bound on "
                "decoration, never a lower bound on protection: a check proven "
                "unable to fire is a valid negative result, while one proven "
                "able to fire is not a guarantee it will on production data."
            ),
            "value": {
                "clauses": len(result.verdicts),
                "actionable": len(result.actionable),
                "servers": sorted(servers),
                "engine": engine,
            },
        }
    ]
    return annotated


__all__ = [
    "DATABASE_SERVERS",
    "FILE_SERVERS",
    "LIBRARY_METRICS",
    "STORE_ENFORCEABLE",
    "annotate",
    "answered_by",
    "clauses_from_odcs",
    "server_types",
    "soundness_property",
]
