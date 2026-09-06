"""Counterexamples: the witness, broken in exactly one promise.

Two properties make a mutation a grade rather than a smoke test.

It sits on the boundary. For `max: 100` the counterexample is 101, not a
billion. A check written with `>=` where the contract means `>` passes every
gross violation and fails only at the edge, and an off-by-one on a threshold is
the commonest real defect in a rule set -- so a mutation far from the boundary
grades the check on the one input it was always going to get right.

It moves one cell. Rebuilding the frame with different data would change every
aggregate at once, and a firing check could then be responding to any of them;
attribution would be guesswork. Changing a single cell in a single column means
the only column-scoped check with a reason to fire is the one that reads that
column, so a different column's check firing is a real finding rather than an
artifact of the mutation.

Table-scoped clauses -- row count, null share, freshness -- are the exception
by nature: their violation *is* a property of the whole frame. They are marked
as such so the grader excludes them from the column-scoping judgment instead of
reporting every one of them misattributed.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import polars as pl

from heldtospec.contracts.clauses import Clause, ClauseKind
from heldtospec.contracts.mapper import parse_duration
from heldtospec.contracts.prove.witness import ColumnPlan, dtype_for, matches

#: How far past a numeric bound a counterexample sits. Integers move by exactly
#: one, which is what makes an inclusive/exclusive comparison error visible. A
#: float moves by a relative epsilon instead: the tightest possible step is one
#: ULP, and a check that fails to notice a 1e-16 excursion is not defective in
#: any sense a data team would act on -- reporting it vacuous would be a false
#: accusation, which is the one failure this tool cannot afford.
_FLOAT_EPSILON_RATIO = 1e-6


@dataclass
class Mutation:
    """A counterexample, and the columns it touched."""

    frame: pl.DataFrame
    changed_columns: frozenset[str]
    #: Set when the frame's shape or every-row content changed, so the grader
    #: knows aggregates moved for legitimate reasons.
    table_scoped: bool = False
    description: str = ""


#: Clause kinds whose counterexample changes one cell of one named column.
#: Everything else moves the frame as a whole, by nature: a row count or a null
#: share has no single cell to break.
_COLUMN_SCOPED = frozenset(
    {
        ClauseKind.NOT_NULL,
        ClauseKind.UNIQUE,
        ClauseKind.ALLOWED_VALUES,
        ClauseKind.RANGE_MIN,
        ClauseKind.RANGE_MAX,
        ClauseKind.REGEX,
        ClauseKind.TYPE,
        ClauseKind.REFERENCES,
    }
)


class Ungradeable(Exception):
    """No counterexample could be constructed for this clause.

    Raised rather than returned as None so the reason travels with the refusal.
    A clause reported ungradeable without a reason is indistinguishable from one
    nobody got round to, which is the distinction the register exists to keep.
    """


def _numeric_step(bound: float, dtype: pl.DataType) -> float:
    if dtype.is_integer():
        return 1.0
    return max(abs(bound) * _FLOAT_EPSILON_RATIO, _FLOAT_EPSILON_RATIO)


def _set_cell(frame: pl.DataFrame, column: str, value: Any) -> pl.DataFrame:
    """Replace row 0 of one column, leaving dtype and every other cell alone."""
    return frame.with_columns(
        pl.when(pl.int_range(pl.len()) == 0)
        .then(pl.lit(value, dtype=frame.schema[column]))
        .otherwise(pl.col(column))
        .alias(column)
    )


def _outside_allowed(allowed: list[Any], dtype: pl.DataType) -> Any:
    if dtype.is_numeric():
        numeric = [v for v in allowed if isinstance(v, (int, float))]
        return (max(numeric) + 1) if numeric else 1
    if dtype == pl.Boolean():
        raise Ungradeable(
            "a boolean column has only two inhabitants, and both are in the "
            "allowed set, so no value outside it exists"
        )
    candidate = "__not_allowed__"
    while candidate in {str(v) for v in allowed}:
        candidate += "_"
    return candidate


def _break_regex(pattern: str, sample: str) -> str:
    # Tried in order of how little they disturb the string, so the counter-
    # example stays as close to a real value as the pattern allows.
    probes = [
        sample[:-1] + "\x00" if sample else "\x00",
        sample + "!",
        sample[:-1] if len(sample) > 1 else "",
        "",
        "\x00\x00\x00",
    ]
    for probe in probes:
        if not matches(pattern, probe):
            return probe
    raise Ungradeable(
        f"every probe still satisfies {pattern!r}; the pattern appears to "
        "admit any string, so no counterexample distinguishes it"
    )


#: Candidate storage types that still hold the same values, in order of
#: preference. Casting to an unrelated type is not a type counterexample, it is
#: a data counterexample: `String -> Int64` turns every value into null, which
#: breaks the column's `not_null` and `allowed_values` promises at the same time
#: and leaves the grader unable to say which clause a firing check was
#: answering. Every candidate round-trips the values intact.
#:
#: Several per source, because being lossless is not sufficient. The target
#: must also be a type the *declared* string rejects, and a contract saying
#: `type: Datetime` deliberately accepts any parameterisation of it -- so
#: `Datetime(us) -> Datetime(ms)` preserves the values, changes the dtype, and
#: violates nothing. It produced a `vacuous` verdict against a check that was
#: behaving correctly, which is the one error this tool cannot afford. The
#: operator now walks the candidates until one is genuinely refused.
_TYPE_SWAPS: tuple[tuple[pl.DataType, tuple[pl.DataType, ...]], ...] = (
    (pl.String(), (pl.Categorical(),)),
    (pl.Boolean(), (pl.Int8(), pl.Int64())),
    (pl.Int8(), (pl.Int16(), pl.Int64())),
    (pl.Int16(), (pl.Int32(), pl.Int64())),
    (pl.Int32(), (pl.Int64(),)),
    (pl.Int64(), (pl.Float64(),)),
    (pl.UInt8(), (pl.UInt16(), pl.Int64())),
    (pl.UInt16(), (pl.UInt32(), pl.Int64())),
    (pl.UInt32(), (pl.UInt64(), pl.Int64())),
    (pl.UInt64(), (pl.Float64(),)),
    (pl.Float32(), (pl.Float64(),)),
    (pl.Float64(), (pl.Float32(), pl.Int64())),
    (pl.Date(), (pl.Datetime(time_unit="us"), pl.Int32())),
    (pl.Datetime(time_unit="us"), (pl.Datetime(time_unit="ms"), pl.Int64())),
)


def _candidate_dtypes(dtype: pl.DataType) -> tuple[pl.DataType, ...]:
    for source, targets in _TYPE_SWAPS:
        if dtype == source:
            return targets
    return (pl.String(),)


def mutate(
    witness: pl.DataFrame,
    clause: Clause,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame] | None = None,
) -> Mutation:
    """Break exactly the promise `clause` makes, and nothing else."""
    parents = parents or {}

    if clause.column is not None and clause.column not in witness.columns:
        raise Ungradeable(f"column {clause.column!r} is not present in the witness")

    operator = _OPERATORS.get(clause.kind)
    if operator is None:
        raise Ungradeable(
            f"no counterexample operator exists for {clause.kind.value}; a "
            "hand-written fixture is the only way to grade it"
        )

    # Bound once, so every column-scoped operator receives a name the type
    # checker knows is a column rather than an optional one. A clause of a
    # column kind with no column is a register defect, not a grading outcome,
    # and refusing is the only honest answer to it.
    if clause.kind in _COLUMN_SCOPED and clause.column is None:
        raise Ungradeable(f"{clause.kind.value} names no column to mutate")

    return operator(witness, clause, clause.column or "", plans, parents)


def _mutate_not_null(
    witness: pl.DataFrame,
    clause: Clause,
    column: str,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
) -> Mutation:
    return Mutation(
        _set_cell(witness, column, None),
        frozenset({column}),
        description=f"{column}: one cell set null",
    )


def _mutate_unique(
    witness: pl.DataFrame,
    clause: Clause,
    column: str,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
) -> Mutation:
    if witness.height < 2:
        raise Ungradeable("a duplicate needs at least two rows")
    neighbour = witness[column][1]
    return Mutation(
        _set_cell(witness, column, neighbour),
        frozenset({column}),
        description=f"{column}: one cell duplicated from its neighbour",
    )


def _mutate_allowed_values(
    witness: pl.DataFrame,
    clause: Clause,
    column: str,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
) -> Mutation:
    value = _outside_allowed(list(clause.value), witness.schema[column])
    return Mutation(
        _set_cell(witness, column, value),
        frozenset({column}),
        description=f"{column}: one cell set to {value!r}, outside the set",
    )


def _mutate_range(
    witness: pl.DataFrame,
    clause: Clause,
    column: str,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
) -> Mutation:
    kind = clause.kind
    dtype = witness.schema[column]
    bound = float(clause.value)
    step = _numeric_step(bound, dtype)
    edge_value: float | int = (
        bound - step if kind is ClauseKind.RANGE_MIN else bound + step
    )
    if dtype.is_integer():
        edge_value = int(edge_value)
    elif math.isclose(edge_value, bound):
        raise Ungradeable(
            f"bound {bound!r} and its neighbour are indistinguishable at this precision"
        )
    edge = "below the floor" if kind is ClauseKind.RANGE_MIN else "above the ceiling"
    return Mutation(
        _set_cell(witness, column, edge_value),
        frozenset({column}),
        description=f"{column}: one cell at {edge_value!r}, {edge}",
    )


def _mutate_regex(
    witness: pl.DataFrame,
    clause: Clause,
    column: str,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
) -> Mutation:
    sample = witness[column][0]
    broken = _break_regex(str(clause.value), "" if sample is None else str(sample))
    return Mutation(
        _set_cell(witness, column, broken),
        frozenset({column}),
        description=f"{column}: one cell set to a value the pattern rejects",
    )


def _mutate_type(
    witness: pl.DataFrame,
    clause: Clause,
    column: str,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
) -> Mutation:
    from heldtospec.metrics.schema_checks import _types_match

    declared = str(clause.value)
    attempts: list[str] = []

    for target_dtype in _candidate_dtypes(dtype_for(declared)):
        # The declared string is what the check compares against, and a bare
        # `type: Datetime` accepts every parameterisation of it. A target the
        # declaration still matches is not a counterexample -- running it would
        # blame a correct check for staying quiet about data that does in fact
        # conform.
        if _types_match(declared, str(target_dtype)):
            attempts.append(f"{target_dtype} still satisfies {declared!r}")
            continue

        try:
            mutated = witness.with_columns(
                pl.col(column).cast(target_dtype, strict=True)
            )
        except Exception as e:  # noqa: BLE001 - reported, not raised
            attempts.append(f"{target_dtype} loses values ({type(e).__name__})")
            continue

        # A cast that silently produced nulls is not a type counterexample; it
        # would break this column's other promises too and make the verdict
        # unreadable.
        if mutated[column].null_count() != witness[column].null_count():
            attempts.append(f"{target_dtype} changes the null count")
            continue

        return Mutation(
            mutated,
            frozenset({column}),
            table_scoped=True,
            description=f"{column}: column re-typed to {target_dtype}, values intact",
        )

    raise Ungradeable(
        f"no re-typing of {column} both preserves its values and violates "
        f"{declared!r}: " + "; ".join(attempts)
    )


def _mutate_references(
    witness: pl.DataFrame,
    clause: Clause,
    column: str,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
) -> Mutation:
    alias, _, parent_column = str(clause.value).partition(".")
    parent = parents.get(alias)
    if parent is None or parent_column not in parent.columns:
        raise Ungradeable(
            f"parent table {alias!r} was not supplied, so an orphan key "
            "cannot be distinguished from a valid one"
        )
    existing = set(parent[parent_column].to_list())
    dtype = witness.schema[column]
    orphan: Any = "__orphan__" if dtype.is_(pl.String()) else 10**9
    while orphan in existing:
        orphan = orphan + "_" if isinstance(orphan, str) else orphan + 1
    return Mutation(
        _set_cell(witness, column, orphan),
        frozenset({column}),
        description=f"{column}: one key set to {orphan!r}, absent from {alias}",
    )


def _mutate_min_rows(
    witness: pl.DataFrame,
    clause: Clause,
    column: str,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
) -> Mutation:
    rows = int(clause.value) - 1
    if rows < 0:
        raise Ungradeable("a row floor of zero cannot be undercut")
    return Mutation(
        witness.head(rows),
        frozenset(witness.columns),
        table_scoped=True,
        description=f"table: truncated to {rows} rows, one short of the floor",
    )


def _mutate_max_null(
    witness: pl.DataFrame,
    clause: Clause,
    column: str,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
) -> Mutation:
    limit = float(clause.value)
    nullable = [name for name, plan in plans.items() if plan.nullable]
    if not nullable:
        raise Ungradeable(
            "every column is declared non-null, so exceeding the null "
            "share would violate a different clause as well"
        )
    target_column = nullable[0]
    # One row past the limit, computed from the frame's own height so the
    # excursion is minimal rather than a round number that would also pass
    # a much looser check.
    needed = math.floor(limit * witness.height) + 1
    if needed > witness.height:
        raise Ungradeable(
            f"a null share above {limit} would need more rows than the witness has"
        )
    return Mutation(
        witness.with_columns(
            pl.when(pl.int_range(pl.len()) < needed)
            .then(pl.lit(None, dtype=witness.schema[target_column]))
            .otherwise(pl.col(target_column))
            .alias(target_column)
        ),
        frozenset({target_column}),
        table_scoped=True,
        description=(
            f"{target_column}: {needed} of {witness.height} rows nulled, "
            f"one past the {limit} share"
        ),
    )


def _mutate_freshness(
    witness: pl.DataFrame,
    clause: Clause,
    column: str,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
) -> Mutation:
    spec = clause.value
    stamp_column = spec.get("timestamp_column")
    if stamp_column not in witness.columns:
        raise Ungradeable(
            f"freshness names timestamp column {stamp_column!r}, which the "
            "contract does not declare"
        )
    seconds = parse_duration(str(spec.get("max_age")))
    newest = witness[stamp_column].max()
    if newest is None:
        raise Ungradeable(f"{stamp_column} holds no timestamp to age")
    shift = timedelta(seconds=seconds + 60)
    return Mutation(
        witness.with_columns((pl.col(stamp_column) - shift).alias(stamp_column)),
        frozenset({stamp_column}),
        table_scoped=True,
        description=(
            f"{stamp_column}: every row aged past the {spec.get('max_age')} limit"
        ),
    )


#: Which operator breaks which promise. A mapping rather than a chain, so that
#: `MECHANICAL_KINDS` in `clauses.py` -- the *declaration* that a kind can be
#: counterexampled -- has something concrete to be checked against. The two are
#: written independently and a test holds them together; a single list would
#: make the claim unfalsifiable.
_OPERATORS: dict[ClauseKind, Callable[..., Mutation]] = {
    ClauseKind.NOT_NULL: _mutate_not_null,
    ClauseKind.UNIQUE: _mutate_unique,
    ClauseKind.ALLOWED_VALUES: _mutate_allowed_values,
    ClauseKind.RANGE_MIN: _mutate_range,
    ClauseKind.RANGE_MAX: _mutate_range,
    ClauseKind.REGEX: _mutate_regex,
    ClauseKind.TYPE: _mutate_type,
    ClauseKind.REFERENCES: _mutate_references,
    ClauseKind.MIN_ROWS: _mutate_min_rows,
    ClauseKind.MAX_NULL_PERCENTAGE: _mutate_max_null,
    ClauseKind.FRESHNESS: _mutate_freshness,
}
