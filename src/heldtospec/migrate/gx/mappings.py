"""GX expectation type -> heldtospec check, with the unit conversion that matters.

GX's ``mostly`` is a **fraction** (``mostly: 0.95`` = 95% of values must pass).
Every percentage metric in heldtospec returns **0-100**::

    column_null_percentage       on 1 null of 10 rows    -> 10.0
    column_uniqueness_percentage on 9 unique of 10       -> 90.0
    range_check(min=1, max=9)    on 3 of 4 in range      -> 75.0

so a `mostly` value must be scaled by 100 before it becomes a threshold. It was
not, which produced thresholds off by a factor of 100 in whichever direction the
mapping happened to point - `min: 0.9` on a 0-100 metric passes on any data at
all, and `max: 0.1` on a null percentage fails on any data with a single null.

The other trap this file walked into: a metric's *unit and direction* have to be
read off the metric, not assumed. ``allowed_values`` is a **count of violating
rows** whose own docstring says ``max: 0`` - the mapping asked for ``min:
mostly`` on it, which fails on clean data and passes on dirty. ``enum_check`` is
the percentage-shaped sibling, and is what an ``expect_column_values_to_be_in_set``
with a ``mostly`` actually means.
"""

import math
from dataclasses import dataclass, field
from typing import Any, Callable, TypeVar

from heldtospec.log import logger

# `mostly` is a fraction; heldtospec percentage metrics are 0-100.
PERCENT = 100.0


@dataclass
class HeldToSpecCheckDef:
    """Definition of a single heldtospec check derived from an expectation.

    ``params`` are arguments to the *metric*; ``thresholds`` are the pass/fail
    rule applied to its result. They go to different places in the generated
    config - a threshold merged into ``parameters`` is passed to the metric,
    which rejects it - so they are kept apart here all the way through.

    ``column`` is the column the expectation is about, or ``None`` for a
    table-level one. It is *not* a metric parameter: column targeting is done
    by ``scope: each_column`` plus ``column_metrics``, and the column metrics
    below declare no parameters at all.
    """

    name: str  # Metric name
    params: dict[str, Any] = field(default_factory=dict)
    thresholds: dict[str, Any] | None = None
    column: str | None = None


MappingFunc = Callable[[dict[str, Any]], HeldToSpecCheckDef | None]
_MappingFunc = TypeVar("_MappingFunc", bound=MappingFunc)


class ExpectationMapper:
    """Registry for GX expectation mappings."""

    _registry: dict[str, MappingFunc] = {}

    @classmethod
    def register(cls, expectation_type: str) -> Callable[[_MappingFunc], _MappingFunc]:
        """Decorator to register a mapping function."""

        def decorator(func: _MappingFunc) -> _MappingFunc:
            cls._registry[expectation_type] = func
            return func

        return decorator

    @classmethod
    def map(
        cls, expectation_type: str, kwargs: dict[str, Any]
    ) -> HeldToSpecCheckDef | None:
        """Map a GX expectation to a heldtospec check definition."""
        mapper = cls._registry.get(expectation_type)
        if not mapper:
            return None
        check_def = mapper(kwargs)

        # Record which column the expectation is about. This used to be written
        # into `params`, and every column metric here declares no parameters, so
        # the generated config failed at run time on every single check:
        #
        #   Metric 'column_null_percentage' does not accept 'column', 'max'.
        #       It accepts: no parameters.
        if check_def and "column" in kwargs:
            check_def.column = kwargs["column"]

        return check_def

    @classmethod
    def get_supported_expectations(cls) -> list[str]:
        return list(cls._registry.keys())


def _mostly(kwargs: dict[str, Any]) -> float:
    """GX's `mostly` as a percentage. Absent means all values must pass.

    Every unusable value resolves to 1.0 -- "all values must pass" -- because
    that is both what an absent `mostly` means and the strictest reading
    available. A migration that guesses leniently would hand back a suite
    that passes on data the original refused, which is the one outcome worse
    than failing to migrate.

    `None` is not an absent key. An exported suite can carry `"mostly": null`
    where a tool serialised a default, and `kwargs.get("mostly", 1.0)`
    returns that `None` rather than the fallback, so the whole migration died
    with `TypeError: float() argument must be a string or a real number, not
    'NoneType'` -- no expectation named, no file named.

    Out-of-range values resolve to 1.0 too, rather than being clamped to the
    nearer bound. GX documents `mostly` as a fraction in [0, 1]. Passing
    `mostly: 50` through -- written by someone who meant fifty percent --
    yields a 5000% threshold a percentage metric can never reach, so every
    migrated check of that column fails forever for a reason the config does
    not show. But clamping is not the answer either: it sends `mostly: -0.5`
    to 0.0, the most permissive threshold there is, which is the lenient
    guess this function exists to avoid. Both ends go to 1.0.
    """
    raw = kwargs.get("mostly", 1.0)
    if raw is None:
        return PERCENT

    try:
        fraction = float(raw)
    except (TypeError, ValueError):
        logger.warning(
            "GX 'mostly' is %r, which is not a number; migrating as 1.0 "
            "(all values must pass).",
            raw,
        )
        return PERCENT

    if not math.isfinite(fraction) or not 0.0 <= fraction <= 1.0:
        logger.warning(
            "GX 'mostly' is %r, outside the documented 0.0-1.0 range; "
            "migrating as 1.0 (all values must pass).",
            raw,
        )
        return PERCENT

    return fraction * PERCENT


# --- Null Checks ---


@ExpectationMapper.register("expect_column_values_to_not_be_null")
def map_not_null(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    # `mostly` is the share that must be non-null, so the share that may be
    # null is the complement: mostly=0.9 -> at most 10% nulls -> `max: 10.0`.
    return HeldToSpecCheckDef(
        name="column_null_percentage",
        thresholds={"max": PERCENT - _mostly(kwargs)},
    )


@ExpectationMapper.register("expect_column_values_to_be_null")
def map_be_null(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    # The mirror image: at least `mostly` of the values must be null.
    return HeldToSpecCheckDef(
        name="column_null_percentage", thresholds={"min": _mostly(kwargs)}
    )


# --- Uniqueness ---


@ExpectationMapper.register("expect_column_values_to_be_unique")
def map_unique(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    return HeldToSpecCheckDef(
        name="column_uniqueness_percentage", thresholds={"min": _mostly(kwargs)}
    )


# --- Patterns ---


@ExpectationMapper.register("expect_column_values_to_match_regex")
def map_matches_regex(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    """`regex_match` reports the percentage of values matching the pattern.

    This was reported as unsupported while `regex_match` sat in the registry
    doing exactly this. Regex validation of emails, identifiers and phone
    numbers is among the commonest things a GX suite asserts, so a migration
    that dropped it understated its own success rate and left the user to
    rewrite by hand what the tool could already express.

    GX's `mostly` is a fraction of rows allowed to fail; the metric is a
    percentage that must be met, which is the same conversion every other
    mapping here makes.
    """
    return HeldToSpecCheckDef(
        name="regex_match",
        params={"pattern": kwargs["regex"]},
        thresholds={"min": _mostly(kwargs)},
    )


@ExpectationMapper.register("expect_column_values_to_not_match_regex")
def map_does_not_match_regex(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    """The negation: no more than `1 - mostly` of values may match.

    Expressed as a maximum on the same metric rather than a second one, so a
    suite mixing both directions produces two checks of the same shape.
    """
    return HeldToSpecCheckDef(
        name="regex_match",
        params={"pattern": kwargs["regex"]},
        thresholds={"max": PERCENT - _mostly(kwargs)},
    )


# --- Sets ---


@ExpectationMapper.register("expect_column_values_to_be_in_set")
def map_in_set(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    # `enum_check`, not `allowed_values`. The latter counts violating rows
    # (its docstring says `max: 0`), so a `mostly` cannot be expressed against
    # it at all; `enum_check` returns the compliance percentage this needs.
    return HeldToSpecCheckDef(
        name="enum_check",
        params={"allowed": kwargs.get("value_set", [])},
        thresholds={"min": _mostly(kwargs)},
    )


# --- Range ---


@ExpectationMapper.register("expect_column_values_to_be_between")
def map_between(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    # `range_check` requires both bounds, so a one-sided GX expectation gets an
    # infinite bound on the open side rather than a `None` Polars cannot compare.
    min_val = kwargs.get("min_value")
    max_val = kwargs.get("max_value")

    # `strict_min` / `strict_max` are dropped: range_check's bounds are
    # inclusive and it declares no strictness parameter, so passing one through
    # would be rejected at run time. Say so rather than silently narrowing.
    for key in ("strict_min", "strict_max"):
        if kwargs.get(key):
            logger.warning(
                "GX '%s' is not representable by range_check, whose bounds are "
                "inclusive; the migrated check will accept the boundary value.",
                key,
            )

    return HeldToSpecCheckDef(
        name="range_check",
        params={
            "min": float("-inf") if min_val is None else min_val,
            "max": float("inf") if max_val is None else max_val,
        },
        thresholds={"min": _mostly(kwargs)},
    )


# --- Table Row Counts ---
# These thresholds are absolute counts, not percentages, so `mostly` and the
# 0-100 scaling above do not apply to them.


@ExpectationMapper.register("expect_table_row_count_to_be_between")
def map_row_count_between(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    min_val = kwargs.get("min_value", 0)
    max_val = kwargs.get("max_value")

    thresholds = {}
    if min_val is not None:
        thresholds["min"] = min_val
    if max_val is not None:
        thresholds["max"] = max_val

    return HeldToSpecCheckDef(name="row_count", thresholds=thresholds)


@ExpectationMapper.register("expect_table_row_count_to_equal")
def map_row_count_equal(kwargs: dict[str, Any]) -> HeldToSpecCheckDef | None:
    val = kwargs.get("value")
    if val is None:
        # Without a value there is no expectation to express, and
        # `{"min": None, "max": None}` would be a check that can never fail.
        logger.warning(
            "GX 'expect_table_row_count_to_equal' has no 'value'; skipping it "
            "rather than emitting a check with no bounds."
        )
        return None
    return HeldToSpecCheckDef(
        name="row_count",
        thresholds={"min": val, "max": val},  # Exact match
    )


# --- Aggregates (Mean, Median, Min, Max, Sum) ---
# The metric name becomes the aggregate metric and the GX bounds become
# thresholds on its result. Absolute values again, so no percentage scaling.


def _aggregate(metric: str, kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    thresholds = {}
    if kwargs.get("min_value") is not None:
        thresholds["min"] = kwargs["min_value"]
    if kwargs.get("max_value") is not None:
        thresholds["max"] = kwargs["max_value"]
    return HeldToSpecCheckDef(name=metric, thresholds=thresholds)


@ExpectationMapper.register("expect_column_mean_to_be_between")
def map_mean_between(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    return _aggregate("column_mean", kwargs)


@ExpectationMapper.register("expect_column_median_to_be_between")
def map_median_between(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    return _aggregate("column_median", kwargs)


@ExpectationMapper.register("expect_column_min_to_be_between")
def map_min_between(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    return _aggregate("column_min", kwargs)


@ExpectationMapper.register("expect_column_max_to_be_between")
def map_max_between(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    return _aggregate("column_max", kwargs)


@ExpectationMapper.register("expect_column_sum_to_be_between")
def map_sum_between(kwargs: dict[str, Any]) -> HeldToSpecCheckDef:
    return _aggregate("column_sum", kwargs)
