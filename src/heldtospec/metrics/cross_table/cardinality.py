import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register

CARDINALITIES = ("one_to_one", "one_to_many", "many_to_one", "many_to_many")


def _unknown_cardinality(expected: object) -> str:
    return (
        f"Unknown cardinality {expected!r}. "
        f"Expected one of: {', '.join(CARDINALITIES)}."
    )


def _get_cardinality(
    df: pl.LazyFrame,
    column: str,
    ref_df: pl.LazyFrame,
    ref_column: str,
) -> tuple[str, bool, bool]:
    """
    Helper function to determine cardinality between two tables.
    Returns (cardinality_type, child_unique, parent_unique).
    """
    # Check child uniqueness (non-nulls)
    child_stats = df.select(
        pl.col(column).drop_nulls().n_unique().alias("unique"),
        pl.col(column).drop_nulls().len().alias("total"),
    ).collect()

    child_unique_count = child_stats.item(0, "unique")
    child_total = child_stats.item(0, "total")
    child_is_unique = (child_unique_count == child_total) if child_total > 0 else True

    # Check parent uniqueness (non-nulls)
    parent_stats = ref_df.select(
        pl.col(ref_column).drop_nulls().n_unique().alias("unique"),
        pl.col(ref_column).drop_nulls().len().alias("total"),
    ).collect()

    parent_unique_count = parent_stats.item(0, "unique")
    parent_total = parent_stats.item(0, "total")
    parent_is_unique = (
        (parent_unique_count == parent_total) if parent_total > 0 else True
    )

    if child_is_unique and parent_is_unique:
        cardinality = "one_to_one"
    elif not child_is_unique and parent_is_unique:
        cardinality = "many_to_one"
    elif child_is_unique and not parent_is_unique:
        cardinality = "one_to_many"
    else:
        cardinality = "many_to_many"

    return cardinality, child_is_unique, parent_is_unique


@register(
    description="Detect the cardinality of a join relationship (1:1, N:1, 1:N, N:M)",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "column": {
            "type": str,
            "required": True,
            "description": "FK column in child table",
        },
        "parent": {
            "type": str,
            "required": True,
            "description": "Alias of parent table",
        },
        "parent_column": {
            "type": str,
            "required": True,
            "description": "PK column in parent table",
        },
    },
)
def join_cardinality(
    df: pl.LazyFrame,
    column: str,
    references: dict[str, pl.LazyFrame],
    parent: str,
    parent_column: str,
) -> MetricResult:
    """Detect join cardinality type."""
    if not references or parent not in references:
        return MetricResult(
            value=None, error=f"Parent '{parent}' not found in references"
        )

    parent_df = references[parent]

    # Validate columns
    schema = df.collect_schema()
    if column not in schema.names():
        return MetricResult(value=None, error=f"Column '{column}' not found")

    parent_schema = parent_df.collect_schema()
    if parent_column not in parent_schema.names():
        return MetricResult(
            value=None, error=f"Parent column '{parent_column}' not found"
        )

    try:
        card_type, child_u, parent_u = _get_cardinality(
            df, column, parent_df, parent_column
        )

        return MetricResult(
            value=1.0,  # Always pass, just informational
            details={
                "cardinality": card_type,
                "child_unique": child_u,
                "parent_unique": parent_u,
            },
        )
    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Verify that the join cardinality matches the expected type",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "column": {"type": str, "required": True},
        "parent": {"type": str, "required": True},
        "parent_column": {"type": str, "required": True},
        "expected": {
            "type": str,
            "required": True,
            "description": "Expected cardinality: one_to_one, many_to_one, one_to_many, many_to_many",
        },
    },
)
def cardinality_match(
    df: pl.LazyFrame,
    column: str,
    references: dict[str, pl.LazyFrame],
    parent: str,
    parent_column: str,
    expected: str,
) -> MetricResult:
    """Verify join cardinality matches expectation."""
    if not references or parent not in references:
        return MetricResult(
            value=None, error=f"Parent '{parent}' not found in references"
        )

    if expected not in CARDINALITIES:
        # A typo used to be indistinguishable from a genuine mismatch: both
        # returned 0.0. `expected: one_to_1` reported the data as wrong.
        return MetricResult(value=None, error=_unknown_cardinality(expected))

    parent_df = references[parent]

    try:
        card_type, child_u, parent_u = _get_cardinality(
            df, column, parent_df, parent_column
        )

        match = card_type == expected

        return MetricResult(
            value=1.0 if match else 0.0,
            details={
                "actual": card_type,
                "expected": expected,
                "child_unique": child_u,
                "parent_unique": parent_u,
            },
        )
    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Identify keys that violate the expected cardinality constraint",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "column": {"type": str, "required": True},
        "parent": {"type": str, "required": True},
        "parent_column": {"type": str, "required": True},
        "expected": {"type": str, "required": True},
        "sample_size": {"type": int, "default": 10},
    },
)
def cardinality_violations(
    df: pl.LazyFrame,
    column: str,
    references: dict[str, pl.LazyFrame],
    parent: str,
    parent_column: str,
    expected: str,
    sample_size: int = 10,
) -> MetricResult:
    """Find keys violating cardinality constraints."""
    if not references or parent not in references:
        return MetricResult(
            value=None, error=f"Parent '{parent}' not found in references"
        )

    parent_df = references[parent]

    if expected not in CARDINALITIES:
        return MetricResult(value=None, error=_unknown_cardinality(expected))

    try:
        violations = []
        child_total = 0
        parent_total = 0

        # Determine constraints based on expected
        child_must_be_unique = expected in ("one_to_one", "one_to_many")
        parent_must_be_unique = expected in ("one_to_one", "many_to_one")

        # Check child violations if needed
        if child_must_be_unique:
            offending_children = (
                df.select(column)
                .drop_nulls()
                .filter(pl.col(column).is_duplicated())
                .unique()
            )
            # Counted before it is truncated. `value` used to be
            # `len(violations)`, so it reported the size of the *sample*: a
            # table with 50 offending keys read as 10, 5 or 50 purely
            # according to `sample_size`, and raising a display parameter
            # could push a `max:` threshold from passing to failing.
            child_total = offending_children.select(pl.len()).collect().item()
            child_dupes = offending_children.limit(sample_size).collect()
            violations.extend(child_dupes[column].to_list())

        # Check parent violations if needed (and we haven't found child violations yet or want more)
        # Unconditional: the parent side has to be *counted* even when the
        # child side already filled the sample, or the total is short.
        if parent_must_be_unique:
            offending_parents = (
                parent_df.select(parent_column)
                .drop_nulls()
                .filter(pl.col(parent_column).is_duplicated())
                .unique()
            )
            parent_total = offending_parents.select(pl.len()).collect().item()
            parent_dupes = offending_parents.limit(
                max(0, sample_size - len(violations))
            ).collect()
            violations.extend(parent_dupes[parent_column].to_list())

        # From the counts, not from the sample. Deriving it from the sample
        # meant a child that filled `sample_size` left the type reading
        # "child_duplicates" even when the parent was duplicated too.
        total_violations = child_total + parent_total
        if child_total and parent_total:
            violation_type = "both_duplicates"
        elif child_total:
            violation_type = "child_duplicates"
        elif parent_total:
            violation_type = "parent_duplicates"
        else:
            violation_type = None

        return MetricResult(
            value=total_violations,
            details={
                "violations": violations,
                "violations_truncated": total_violations > len(violations),
                "sample_size": sample_size,
                "violation_type": violation_type,
                "expected": expected,
            },
        )
    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Calculate the cardinality ratio (FK:PK) between child and parent tables",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "column": {
            "type": str,
            "required": True,
            "description": "Foreign key column in child table",
        },
        "parent": {
            "type": str,
            "required": True,
            "description": "Parent table alias from references",
        },
        "parent_column": {
            "type": str,
            "required": True,
            "description": "Primary key column in parent table",
        },
        "ignore_nulls": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "Ignore null FK values in calculation",
        },
    },
)
def cardinality_ratio(
    df: pl.LazyFrame,
    column: str,
    references: dict[str, pl.LazyFrame],
    parent: str,
    parent_column: str,
    ignore_nulls: bool = True,
) -> MetricResult:
    """Average number of child rows per distinct foreign-key value - the join fan-out.

    - Ratio == 1.0: every FK value appears once (one-to-one on the child side)
    - Ratio > 1.0: one-to-many (5.0 = five orders per customer on average)
    - Ratio == 0.0: the child table has no rows

    Formula: cardinality_ratio = child_row_count / distinct_child_fk_count

    The ratio is therefore **never between 0 and 1**: a non-empty child table
    cannot have more distinct FK values than rows. This docstring used to
    claim that "Ratio < 1.0 indicates incomplete FK coverage", which is a case
    the arithmetic cannot produce, and the claim misled at least one test -
    `test_incomplete_relationship` is documented as "(ratio < 1.0)" and
    asserts `value == 1.0`.

    Coverage of the parent is a real and different question, and the counts
    for it were already being computed and then discarded. It is now reported
    as ``details['parent_coverage']`` - the fraction of distinct parent keys
    the child actually references. Two orders pointing at two of five
    customers give a ratio of 1.0 and a coverage of 0.4.

    Note the ratio never consults the parent table, so an orphan FK does not
    lower it; use ``referential_integrity`` or ``orphan_count`` for that.

    Use cases:
    - Verify expected relationship cardinality
    - Detect unexpected join fan-out
    - Monitor changes in data relationships over time
    - Identify potential join performance issues

    Example YAML:
        references:
          customers: customers_table

        column_metrics:
          customer_id:
            - name: cardinality_ratio
              parameters:
                column: customer_id
                parent: customers
                parent_column: id
                ignore_nulls: true

    Args:
        df: Child table (with foreign keys)
        column: FK column name in child table
        references: Dict of referenced tables
        parent: Parent table alias
        parent_column: PK column name in parent table
        ignore_nulls: Whether to exclude null FKs from calculation

    Returns:
        MetricResult with:
            - value: Cardinality ratio (float)
            - details: child_count, parent_count, referenced_parent_count, average_children_per_parent
    """
    if not references or parent not in references:
        return MetricResult(
            value=None, error=f"Parent '{parent}' not found in references"
        )

    parent_df = references[parent]

    try:
        # Count child FK values (excluding nulls if requested)
        child_fk_df = df.select(column)
        if ignore_nulls:
            child_fk_df = child_fk_df.drop_nulls()

        child_stats = child_fk_df.select(
            pl.len().alias("child_count"),
            pl.col(column).n_unique().alias("distinct_fk_count"),
        ).collect()

        child_count = child_stats.item(0, "child_count")
        distinct_fk_count = child_stats.item(0, "distinct_fk_count")

        # Count parent PK values
        parent_stats = (
            parent_df.select(parent_column)
            .drop_nulls()
            .select(
                pl.len().alias("parent_count"),
                pl.col(parent_column).n_unique().alias("unique_parent_count"),
            )
            .collect()
        )

        parent_count = parent_stats.item(0, "parent_count")
        unique_parent_count = parent_stats.item(0, "unique_parent_count")

        # Calculate ratio: child_count / referenced_parent_count
        # This tells us average children per (referenced) parent
        ratio = 0.0 if distinct_fk_count == 0 else child_count / distinct_fk_count

        return MetricResult(
            value=round(ratio, 4),
            details={
                "child_count": child_count,
                "distinct_fk_count": distinct_fk_count,
                "total_parent_count": parent_count,
                "unique_parent_count": unique_parent_count,
                "average_children_per_parent": round(ratio, 2),
                # The "incomplete FK coverage" signal the docstring used to
                # promise from the ratio. The counts were already here.
                "parent_coverage": (
                    round(distinct_fk_count / unique_parent_count, 4)
                    if unique_parent_count
                    else None
                ),
                "relationship_type": _infer_relationship_type(ratio),
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))


def _infer_relationship_type(ratio: float) -> str:
    """Infer relationship type from cardinality ratio.

    The ratio is child rows over distinct child FK values, so it is 0 for an
    empty child table and at least 1 otherwise. Two branches here were
    unreachable - "sparse (very few children)" below 0.1 and "incomplete
    (missing child records)" below 0.9 - and described a shortfall the number
    cannot express. Parent coverage answers that question instead, and is in
    `details`.
    """
    if ratio == 0:
        return "no child rows"
    elif ratio <= 1.1:
        return "one-to-one"
    elif ratio <= 10:
        return "one-to-many (low)"
    elif ratio <= 100:
        return "one-to-many (medium)"
    else:
        return "one-to-many (high)"
