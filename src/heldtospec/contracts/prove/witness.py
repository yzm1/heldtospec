"""One dataset per contract that satisfies every mechanical promise at once.

The witness is the baseline every verdict is read against, which makes it the
one artifact that must not be interesting. If it fails a check, nothing
downstream means anything: a counterexample that also fails tells you only that
the baseline was already broken, and the grader would report the whole contract
over-constrained on the strength of a generator bug.

So the witness is built from the clause register rather than from the compiled
checks. Building it from the checks would make the check set both the thing
under test and the thing that produced the test data -- and a clause the
compiler forgot would silently produce a witness with nothing to satisfy, which
is exactly the blind spot the register exists to remove.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import polars as pl
import rstr

from heldtospec.contracts.clauses import Clause, ClauseKind
from heldtospec.metrics.schema_checks import _normalize_type

#: Rows in a generated witness, unless a `min_rows` clause demands more. Large
#: enough that a one-cell mutation moves a percentage metric by less than a
#: whole point, so a null-share check cannot fire on the rounding.
DEFAULT_ROWS = 24

#: Polars dtypes by normalised contract type name. Anything unrecognised falls
#: back to a string column, which `schema_match` will then correctly refuse --
#: better a visible type failure than a silent substitution.
_DTYPES: dict[str, pl.DataType] = {
    "string": pl.String(),
    "int8": pl.Int8(),
    "int16": pl.Int16(),
    "int32": pl.Int32(),
    "int64": pl.Int64(),
    "uint8": pl.UInt8(),
    "uint16": pl.UInt16(),
    "uint32": pl.UInt32(),
    "uint64": pl.UInt64(),
    "float32": pl.Float32(),
    "float64": pl.Float64(),
    "boolean": pl.Boolean(),
    "date": pl.Date(),
    "datetime": pl.Datetime(time_unit="us"),
    "binary": pl.Binary(),
}


def dtype_for(declared: str) -> pl.DataType:
    return _DTYPES.get(_normalize_type(declared), pl.String())


class WitnessUnsatisfiable(Exception):
    """No frame can satisfy every clause at once, so nothing can be graded.

    Raised rather than papered over. The alternative -- emitting a frame that
    violates one of the promises it was built from -- makes the baseline fail,
    and a failing baseline is reported as the *check* rejecting conforming
    data. The user is then told a working check is over-constrained because the
    generator could not do its job, which is the accusation this whole package
    exists to avoid making.
    """


@dataclass
class ColumnPlan:
    """Everything the register says about one column, gathered in one place."""

    name: str
    declared_type: str
    nullable: bool = True
    unique: bool = False
    allowed_values: list[Any] | None = None
    minimum: float | None = None
    maximum: float | None = None
    regex: str | None = None
    references: str | None = None

    @property
    def dtype(self) -> pl.DataType:
        return dtype_for(self.declared_type)


def plan_columns(clauses: list[Clause]) -> dict[str, ColumnPlan]:
    """Fold the clause list back into one plan per column."""
    plans: dict[str, ColumnPlan] = {}
    for clause in clauses:
        if clause.column is None:
            continue
        plan = plans.get(clause.column)
        if plan is None:
            plan = ColumnPlan(name=clause.column, declared_type="string")
            plans[clause.column] = plan
        if clause.kind is ClauseKind.TYPE:
            plan.declared_type = str(clause.value)
        elif clause.kind is ClauseKind.NOT_NULL:
            plan.nullable = False
        elif clause.kind is ClauseKind.UNIQUE:
            plan.unique = True
        elif clause.kind is ClauseKind.ALLOWED_VALUES:
            plan.allowed_values = list(clause.value)
        elif clause.kind is ClauseKind.RANGE_MIN:
            plan.minimum = float(clause.value)
        elif clause.kind is ClauseKind.RANGE_MAX:
            plan.maximum = float(clause.value)
        elif clause.kind is ClauseKind.REGEX:
            plan.regex = str(clause.value)
        elif clause.kind is ClauseKind.REFERENCES:
            plan.references = str(clause.value)
    return plans


def _numeric_series(plan: ColumnPlan, rows: int, rng: random.Random) -> list[Any]:
    low = plan.minimum if plan.minimum is not None else 0.0
    high = plan.maximum if plan.maximum is not None else low + max(rows, 100)
    if high < low:
        high = low
    integral = "int" in _normalize_type(plan.declared_type)

    if plan.unique:
        # Evenly spaced rather than sampled: on an integer column whose range is
        # narrower than the row count, sampling collides and the uniqueness the
        # witness is supposed to demonstrate is the first thing it breaks.
        span = high - low
        step = (span / max(rows - 1, 1)) if span else 1.0
        values = [low + step * i for i in range(rows)]
        if integral:
            values = [int(round(v)) for v in values]
            if len(set(values)) != rows:
                values = [int(low) + i for i in range(rows)]
        return values

    if integral:
        return [rng.randint(int(low), max(int(low), int(high))) for _ in range(rows)]
    return [rng.uniform(low, high) for _ in range(rows)]


def _string_series(plan: ColumnPlan, rows: int, rng: random.Random) -> list[Any]:
    if plan.allowed_values is not None:
        pool = list(plan.allowed_values)
        if plan.unique and rows > len(pool):
            rows = len(pool)
        # Cycled, not sampled: every allowed value appears, so a check that
        # rejects one of them fails on the witness and is caught as
        # over-constrained rather than passing by luck of the draw.
        return [pool[i % len(pool)] for i in range(rows)]
    if plan.regex:
        generator = rstr.Rstr(rng)
        if plan.unique:
            # A counted `for` rather than a `while` on two conditions. The loop
            # used to be bounded by `attempts < rows * 50`, which is a bound
            # only while that comparison is right -- and a generator that can
            # spin forever on a pathological pattern is a hazard whatever the
            # cause. Mutation made the point concretely: one mutant of that
            # condition ran past a 300-second limit, which the runner rightly
            # counts as killed *without evidence* and refuses to record. A
            # counted loop cannot be turned into a non-terminating one.
            #
            # A dict is the ordered set: `candidate not in seen` over a list was
            # a linear scan per draw.
            seen: dict[str, None] = {}
            attempts = 0
            for attempts in range(1, rows * 50 + 1):  # noqa: B007
                if len(seen) >= rows:
                    break
                seen[generator.xeger(plan.regex)] = None
            if len(seen) < rows:
                # Padding the shortfall with a repeated value used to happen
                # here, and it produced a witness whose `unique` clause was
                # violated by the witness itself -- so the uniqueness check
                # fired on the baseline and was reported over-constrained. The
                # check was correct; the pattern simply has fewer inhabitants
                # than the frame has rows.
                raise WitnessUnsatisfiable(
                    f"column {plan.name!r} is unique and matches "
                    f"{plan.regex!r}, which yielded only {len(seen)} distinct "
                    f"values in {attempts} draws for a {rows}-row witness"
                )
            return list(seen)[:rows]
        return [generator.xeger(plan.regex) for _ in range(rows)]
    if plan.unique:
        return [f"v{i:05d}" for i in range(rows)]
    return [f"v{i % max(rows // 2, 1):05d}" for i in range(rows)]


def _temporal_series(plan: ColumnPlan, rows: int, now: datetime) -> list[Any]:
    # Descending from just before `now`, so the newest row is recent and a
    # freshness clause reading the maximum timestamp passes.
    stamps = [now - timedelta(minutes=i) for i in range(rows)]
    if _normalize_type(plan.declared_type) == "date":
        return [s.date() for s in stamps]
    return [s.replace(tzinfo=None) for s in stamps]


def build_witness(
    clauses: list[Clause],
    *,
    rows: int | None = None,
    seed: int = 20260905,
    now: datetime | None = None,
    parents: dict[str, pl.DataFrame] | None = None,
) -> pl.DataFrame:
    """A frame satisfying every mechanical clause the register lists."""
    rng = random.Random(seed)
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    parents = parents or {}

    required_rows = DEFAULT_ROWS
    for clause in clauses:
        if clause.kind is ClauseKind.MIN_ROWS:
            required_rows = max(required_rows, int(clause.value) + 4)
    rows = rows or required_rows

    plans = plan_columns(clauses)
    columns: dict[str, pl.Series] = {}

    for name, plan in plans.items():
        normalized = _normalize_type(plan.declared_type)

        if plan.references and plan.references.split(".")[0] in parents:
            alias, _, parent_column = plan.references.partition(".")
            keys = parents[alias][parent_column].to_list()
            values: list[Any] = (
                [keys[i % len(keys)] for i in range(rows)] if keys else [None] * rows
            )
        elif plan.allowed_values is not None:
            values = _string_series(plan, rows, rng)
            if len(values) < rows:
                values = [values[i % len(values)] for i in range(rows)]
        elif normalized in {"date", "datetime"}:
            values = _temporal_series(plan, rows, now)
        elif normalized == "boolean":
            values = [bool(i % 2) for i in range(rows)]
        elif normalized.startswith(("int", "uint", "float")):
            values = _numeric_series(plan, rows, rng)
        elif plan.regex:
            values = _string_series(plan, rows, rng)
        else:
            values = _string_series(plan, rows, rng)

        columns[name] = pl.Series(name, values[:rows], dtype=plan.dtype, strict=False)

    if not columns:
        return pl.DataFrame()
    return pl.DataFrame(columns)


def matches(pattern: str, value: object) -> bool:
    """Whether a value satisfies a contract regex, on the same terms the metric uses."""
    try:
        return bool(re.fullmatch(pattern, str(value)))
    except re.error:
        return False
