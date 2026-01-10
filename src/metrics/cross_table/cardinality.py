import polars as pl

from quivra.metric_result import MetricResult
from quivra.registry import register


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

    try:
        violations = []
        violation_type = None

        # Determine constraints based on expected
        child_must_be_unique = expected in ("one_to_one", "one_to_many")
        parent_must_be_unique = expected in ("one_to_one", "many_to_one")

        # Check child violations if needed
        if child_must_be_unique:
            child_dupes = (
                df.select(column)
                .drop_nulls()
                .filter(pl.col(column).is_duplicated())
                .unique()
                .limit(sample_size)
                .collect()
            )
            if not child_dupes.is_empty():
                violations.extend(child_dupes[column].to_list())
                violation_type = "child_duplicates"

        # Check parent violations if needed (and we haven't found child violations yet or want more)
        if parent_must_be_unique and (len(violations) < sample_size):
            parent_dupes = (
                parent_df.select(parent_column)
                .drop_nulls()
                .filter(pl.col(parent_column).is_duplicated())
                .unique()
                .limit(sample_size - len(violations))
                .collect()
            )
            if not parent_dupes.is_empty():
                violations.extend(parent_dupes[parent_column].to_list())
                if violation_type:
                    violation_type = "both_duplicates"
                else:
                    violation_type = "parent_duplicates"

        return MetricResult(
            value=len(violations),
            details={
                "violations": violations,
                "violation_type": violation_type,
                "expected": expected,
            },
        )
    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Calculate the cardinality ratio (FK:PK) between child and parent tables",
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
    """Calculate cardinality ratio (average number of child records per parent record).

    This metric helps understand join multiplicity and detect data quality issues:
    - Ratio ≈ 1.0: One-to-one relationship
    - Ratio > 1.0: One-to-many relationship (e.g., 5.0 = 5 orders per customer on average)
    - Ratio < 1.0: Indicates incomplete FK coverage (some FKs missing or parent has unused records)

    Formula: cardinality_ratio = (child_fk_count) / (distinct_parent_pk_count_referenced)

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
        if distinct_fk_count == 0:
            ratio = 0.0
        else:
            ratio = child_count / distinct_fk_count

        return MetricResult(
            value=round(ratio, 4),
            details={
                "child_count": child_count,
                "distinct_fk_count": distinct_fk_count,
                "total_parent_count": parent_count,
                "unique_parent_count": unique_parent_count,
                "average_children_per_parent": round(ratio, 2),
                "relationship_type": _infer_relationship_type(ratio),
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))


def _infer_relationship_type(ratio: float) -> str:
    """Infer relationship type from cardinality ratio."""
    if ratio < 0.1:
        return "sparse (very few children)"
    elif ratio < 0.9:
        return "incomplete (missing child records)"
    elif 0.9 <= ratio <= 1.1:
        return "one-to-one"
    elif ratio <= 10:
        return "one-to-many (low)"
    elif ratio <= 100:
        return "one-to-many (medium)"
    else:
        return "one-to-many (high)"
