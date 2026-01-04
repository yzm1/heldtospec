import polars as pl

from quivra.metric_result import MetricResult
from quivra.registry import register


@register(
    description="Check if a composite key (multiple columns) is unique across the dataset",
    parameters={
        "columns": {
            "type": list,
            "required": True,
            "description": "List of column names forming the composite key",
        },
        "ignore_nulls": {
            "type": bool,
            "required": False,
            "default": False,
            "description": "If True, rows with any null in the key columns are ignored (not counted as duplicates, just skipped).",
        },
    },
)
def composite_key_unique(
    df: pl.LazyFrame, columns: list[str], ignore_nulls: bool = False
) -> MetricResult:
    """Check if a composite key is unique.

    Returns the count of duplicate rows (Total - Unique).
    If ignore_nulls is True, rows with any null in the key columns are filtered out before checking uniqueness.
    """
    schema = df.collect_schema()
    existing_cols = set(schema.names())

    missing = [col for col in columns if col not in existing_cols]
    if missing:
        return MetricResult(value=None, error=f"Missing columns: {missing}")

    try:
        # Select only the key columns
        key_df = df.select(columns)

        if ignore_nulls:
            # Filter out rows with any nulls in key columns
            key_df = key_df.drop_nulls()

        # We need to count duplicates.
        # Polars doesn't have a direct "count duplicates" on LazyFrame without collecting or grouping.
        # Efficient way: count() - unique().count()

        # We can do this in one go with stats if we want, or just collect the counts.
        # Since we need exact counts, and unique() is expensive anyway, let's try to do it lazily.

        # Plan:
        # 1. Count total rows.
        # 2. Count unique rows.
        # 3. Diff.

        # Note: unique() on LazyFrame returns a LazyFrame.

        counts = key_df.select(
            pl.len().alias("total"), pl.struct(columns).n_unique().alias("unique")
        ).collect()

        total = counts.item(0, "total")
        unique = counts.item(0, "unique")

        duplicates = total - unique

        return MetricResult(
            value=duplicates, details={"total_rows": total, "unique_rows": unique}
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Check referential integrity - count foreign key values that don't exist in the parent table's key column",
    parameters={
        "fk_column": {
            "type": str,
            "required": True,
            "description": "The foreign key column in the child table to validate",
        },
        "parent_values": {
            "type": list,
            "required": True,
            "description": "List of valid parent key values. Pass the unique values from the parent table's primary key column.",
        },
        "ignore_nulls": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, null FK values are ignored (not counted as violations). Default is True.",
        },
    },
)
def referential_integrity(
    df: pl.LazyFrame,
    fk_column: str,
    parent_values: list,
    ignore_nulls: bool = True,
) -> MetricResult:
    """Check referential integrity by comparing FK values against valid parent values.

    Returns the count of orphan foreign key references (FK values not found in parent).
    A value of 0 means perfect referential integrity.

    This metric is designed for scenarios where you have:
    - A child table with a foreign key column
    - A parent table with a primary key column
    - Need to ensure all FK values exist in the parent PK column

    Example usage in YAML:
        column_metrics:
          - cols: [customer_id]
            metrics:
              - name: referential_integrity
                parameters:
                  fk_column: customer_id
                  parent_values: ["CUST001", "CUST002", "CUST003"]  # Or use env vars

    For dynamic parent values, consider using a preprocessor or two-pass approach
    where the first pass collects parent PKs and the second validates FKs.
    """
    schema = df.collect_schema()
    if fk_column not in schema.names():
        return MetricResult(value=None, error=f"FK column '{fk_column}' not found")

    try:
        # Create a set for O(1) lookups
        parent_set = set(parent_values)

        # Get FK column, optionally dropping nulls
        fk_df = df.select(fk_column)
        if ignore_nulls:
            fk_df = fk_df.drop_nulls()

        # Collect unique FK values
        unique_fks = fk_df.unique().collect().to_series().to_list()

        # Count orphans - FKs not in parent set
        orphan_fks = [fk for fk in unique_fks if fk not in parent_set]
        orphan_count = len(orphan_fks)

        # Calculate percentage
        total_unique = len(unique_fks)
        orphan_pct = (orphan_count / total_unique * 100) if total_unique > 0 else 0.0

        return MetricResult(
            value=orphan_count,
            details={
                "total_unique_fk_values": total_unique,
                "orphan_count": orphan_count,
                "orphan_percentage": round(orphan_pct, 2),
                "orphan_values": orphan_fks[:10],  # Limit to first 10 for readability
                "parent_values_count": len(parent_set),
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Calculate the percentage of foreign key values that violate referential integrity",
    parameters={
        "fk_column": {
            "type": str,
            "required": True,
            "description": "The foreign key column in the child table to validate",
        },
        "parent_values": {
            "type": list,
            "required": True,
            "description": "List of valid parent key values",
        },
        "ignore_nulls": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, null FK values are ignored. Default is True.",
        },
    },
)
def referential_integrity_percentage(
    df: pl.LazyFrame,
    fk_column: str,
    parent_values: list,
    ignore_nulls: bool = True,
) -> MetricResult:
    """Check referential integrity and return the orphan percentage.

    Returns the percentage of FK rows that reference non-existent parent values.
    A value of 0.0 means perfect referential integrity.

    Unlike `referential_integrity` which counts unique orphan FK values,
    this metric counts the total number of rows with orphan FK references
    and returns the percentage of all (non-null) FK rows.
    """
    schema = df.collect_schema()
    if fk_column not in schema.names():
        return MetricResult(value=None, error=f"FK column '{fk_column}' not found")

    try:
        parent_set = set(parent_values)

        # Get FK column
        fk_df = df.select(fk_column)

        if ignore_nulls:
            fk_df = fk_df.drop_nulls()

        # Count total rows and orphan rows
        # Use is_in for efficient membership testing
        collected = fk_df.collect()
        total_rows = len(collected)

        if total_rows == 0:
            return MetricResult(
                value=0.0,
                details={"total_rows": 0, "orphan_rows": 0, "orphan_percentage": 0.0},
            )

        # Count rows where FK is NOT in parent set
        orphan_mask = ~collected[fk_column].is_in(list(parent_set))
        orphan_rows = orphan_mask.sum()

        orphan_pct = (orphan_rows / total_rows) * 100

        return MetricResult(
            value=round(orphan_pct, 4),
            details={
                "total_rows": total_rows,
                "orphan_rows": orphan_rows,
                "orphan_percentage": round(orphan_pct, 4),
                "parent_values_count": len(parent_set),
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))
