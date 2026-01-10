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
    description="Check referential integrity using cross-table references - validates FK values exist in parent table",
    parameters={
        "column": {
            "type": str,
            "required": True,
            "description": "The foreign key column in the current table to validate",
        },
        "parent": {
            "type": str,
            "required": True,
            "description": "The alias of the parent table from the 'references:' block",
        },
        "parent_column": {
            "type": str,
            "required": True,
            "description": "The primary key column name in the parent table",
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
    column: str,
    references: dict[str, pl.LazyFrame],
    parent: str,
    parent_column: str,
    ignore_nulls: bool = True,
) -> MetricResult:
    """Check referential integrity by validating FK values exist in parent table.

    Requires 'references' parameter to be injected by the evaluator.
    The parent table must be declared in the task's 'references:' block.

    Returns a ratio of valid FK values (1.0 = perfect integrity, 0.0 = all orphans).

    Example YAML config:
        analysis_tasks:
          - name: validate_orders
            dataset: orders
            scope: each_column

            references:
              customers: customers_source

            column_metrics:
              - cols: [customer_id]
                metrics:
                  - name: referential_integrity
                    parameters:
                      column: customer_id
                      parent: customers
                      parent_column: id

    Args:
        df: The child table (as LazyFrame)
        column: FK column name in child table
        references: Dict of {alias: LazyFrame} injected by evaluator
        parent: Alias of parent table (from references dict)
        parent_column: PK column name in parent table
        ignore_nulls: Whether to ignore null FK values

    Returns:
        MetricResult with:
          - value: Ratio of valid FK references (0.0 to 1.0)
          - passed: True if all FKs are valid (ratio == 1.0)
          - details: orphan_count, total_count, orphan_percentage, sample_orphans
    """
    # Validate inputs
    schema = df.collect_schema()
    if column not in schema.names():
        return MetricResult(
            value=None, error=f"FK column '{column}' not found in table"
        )

    if not references:
        return MetricResult(
            value=None,
            error="No references provided. Add 'references:' block to analysis_tasks config.",
        )

    if parent not in references:
        return MetricResult(
            value=None,
            error=f"Parent table '{parent}' not found in references. "
            f"Available: {list(references.keys())}",
        )

    parent_df = references[parent]

    # Validate parent column exists
    parent_schema = parent_df.collect_schema()
    if parent_column not in parent_schema.names():
        return MetricResult(
            value=None,
            error=f"Parent column '{parent_column}' not found in parent table '{parent}'",
        )

    try:
        # Get unique FK values
        fk_df = df.select(column)
        if ignore_nulls:
            fk_df = fk_df.drop_nulls()

        # Get unique parent values
        parent_values = parent_df.select(pl.col(parent_column)).unique()

        # Anti-join to find orphans (FK values not in parent)
        orphans = fk_df.join(
            parent_values, left_on=column, right_on=parent_column, how="anti"
        )

        # Collect counts
        orphan_count = orphans.select(pl.count()).collect().item()
        total_count = fk_df.select(pl.count()).collect().item()

        # Calculate valid ratio
        valid_ratio = 1.0 - (orphan_count / total_count) if total_count > 0 else 1.0
        orphan_pct = (orphan_count / total_count * 100) if total_count > 0 else 0.0

        # Get sample orphan values
        sample_orphans = []
        if orphan_count > 0:
            sample_orphans = orphans.unique().limit(10).collect().to_series().to_list()

        return MetricResult(
            value=valid_ratio,
            details={
                "orphan_count": orphan_count,
                "total_count": total_count,
                "valid_count": total_count - orphan_count,
                "orphan_percentage": round(orphan_pct, 2),
                "sample_orphans": sample_orphans,
                "parent_table": parent,
                "parent_column": parent_column,
                "fk_column": column,
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=f"{type(e).__name__}: {str(e)}")


@register(
    description="Count foreign key values that don't exist in parent table (orphan rows)",
    parameters={
        "column": {
            "type": str,
            "required": True,
            "description": "The foreign key column in the current table to validate",
        },
        "parent": {
            "type": str,
            "required": True,
            "description": "The alias of the parent table from the 'references:' block",
        },
        "parent_column": {
            "type": str,
            "required": True,
            "description": "The primary key column name in the parent table",
        },
        "ignore_nulls": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, null FK values are ignored. Default is True.",
        },
    },
)
def orphan_count(
    df: pl.LazyFrame,
    column: str,
    references: dict[str, pl.LazyFrame],
    parent: str,
    parent_column: str,
    ignore_nulls: bool = True,
) -> MetricResult:
    """Count foreign key values that don't exist in parent table.

    Simpler version of referential_integrity that returns the raw orphan count
    instead of a ratio. Useful for absolute thresholds (e.g., fail if orphan_count > 10).

    Example YAML config:
        analysis_tasks:
          - name: validate_orders
            dataset: orders
            scope: each_column

            references:
              customers: customers_source

            column_metrics:
              - cols: [customer_id]
                metrics:
                  - name: orphan_count
                    parameters:
                      column: customer_id
                      parent: customers
                      parent_column: id
                    threshold:
                      max: 0  # Fail if any orphans

    Args:
        df: The child table (as LazyFrame)
        column: FK column name in child table
        references: Dict of {alias: LazyFrame} injected by evaluator
        parent: Alias of parent table (from references dict)
        parent_column: PK column name in parent table
        ignore_nulls: Whether to ignore null FK values

    Returns:
        MetricResult with:
          - value: Number of orphan FK rows
          - details: total_count, orphan_percentage, sample_orphans
    """
    # Validate inputs
    schema = df.collect_schema()
    if column not in schema.names():
        return MetricResult(
            value=None, error=f"FK column '{column}' not found in table"
        )

    if not references:
        return MetricResult(
            value=None,
            error="No references provided. Add 'references:' block to analysis_tasks config.",
        )

    if parent not in references:
        return MetricResult(
            value=None,
            error=f"Parent table '{parent}' not found in references. "
            f"Available: {list(references.keys())}",
        )

    parent_df = references[parent]

    # Validate parent column exists
    parent_schema = parent_df.collect_schema()
    if parent_column not in parent_schema.names():
        return MetricResult(
            value=None,
            error=f"Parent column '{parent_column}' not found in parent table '{parent}'",
        )

    try:
        # Get unique FK values
        fk_df = df.select(column)
        if ignore_nulls:
            fk_df = fk_df.drop_nulls()

        # Get unique parent values
        parent_values = parent_df.select(pl.col(parent_column)).unique()

        # Anti-join to find orphans
        orphans = fk_df.join(
            parent_values, left_on=column, right_on=parent_column, how="anti"
        )

        # Collect counts
        orphan_count = orphans.select(pl.count()).collect().item()
        total_count = fk_df.select(pl.count()).collect().item()

        # Calculate percentage
        orphan_pct = (orphan_count / total_count * 100) if total_count > 0 else 0.0

        # Get sample orphan values
        sample_orphans = []
        if orphan_count > 0:
            sample_orphans = orphans.unique().limit(10).collect().to_series().to_list()

        return MetricResult(
            value=orphan_count,
            details={
                "total_count": total_count,
                "orphan_percentage": round(orphan_pct, 2),
                "sample_orphans": sample_orphans,
                "parent_table": parent,
                "parent_column": parent_column,
                "fk_column": column,
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=f"{type(e).__name__}: {str(e)}")


@register(
    description="Return sample rows with orphan FK values for debugging (rows that fail referential integrity)",
    parameters={
        "column": {
            "type": str,
            "required": True,
            "description": "The foreign key column in the current table to validate",
        },
        "parent": {
            "type": str,
            "required": True,
            "description": "The alias of the parent table from the 'references:' block",
        },
        "parent_column": {
            "type": str,
            "required": True,
            "description": "The primary key column name in the parent table",
        },
        "sample_size": {
            "type": int,
            "required": False,
            "default": 10,
            "description": "Number of sample orphan rows to return. Default is 10.",
        },
        "ignore_nulls": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, null FK values are ignored. Default is True.",
        },
    },
)
def orphan_rows(
    df: pl.LazyFrame,
    column: str,
    references: dict[str, pl.LazyFrame],
    parent: str,
    parent_column: str,
    sample_size: int = 10,
    ignore_nulls: bool = True,
) -> MetricResult:
    """Return sample rows with orphan FK values for debugging.

    Unlike orphan_count which just returns a count, this metric returns the actual
    rows that have orphan FK values. Useful for debugging referential integrity issues.

    Example YAML config:
        analysis_tasks:
          - name: debug_orders
            dataset: orders
            scope: table

            references:
              customers: customers_source

            table_metrics:
              - name: orphan_rows
                parameters:
                  column: customer_id
                  parent: customers
                  parent_column: id
                  sample_size: 20

    Args:
        df: The child table (as LazyFrame)
        column: FK column name in child table
        references: Dict of {alias: LazyFrame} injected by evaluator
        parent: Alias of parent table (from references dict)
        parent_column: PK column name in parent table
        sample_size: Number of sample rows to return
        ignore_nulls: Whether to ignore null FK values

    Returns:
        MetricResult with:
          - value: Number of orphan rows
          - details: orphan_count, sample_rows (list of dicts), columns
    """
    # Validate inputs
    schema = df.collect_schema()
    if column not in schema.names():
        return MetricResult(
            value=None, error=f"FK column '{column}' not found in table"
        )

    if not references:
        return MetricResult(
            value=None,
            error="No references provided. Add 'references:' block to analysis_tasks config.",
        )

    if parent not in references:
        return MetricResult(
            value=None,
            error=f"Parent table '{parent}' not found in references. "
            f"Available: {list(references.keys())}",
        )

    parent_df = references[parent]

    # Validate parent column exists
    parent_schema = parent_df.collect_schema()
    if parent_column not in parent_schema.names():
        return MetricResult(
            value=None,
            error=f"Parent column '{parent_column}' not found in parent table '{parent}'",
        )

    try:
        # Get parent values
        parent_values = parent_df.select(pl.col(parent_column)).unique()

        # Filter child table if needed
        child_df = df
        if ignore_nulls:
            child_df = child_df.filter(pl.col(column).is_not_null())

        # Anti-join to find orphan rows (not just values)
        orphan_rows_df = child_df.join(
            parent_values, left_on=column, right_on=parent_column, how="anti"
        )

        # Collect sample
        orphan_count_total = orphan_rows_df.select(pl.count()).collect().item()
        sample_df = orphan_rows_df.limit(sample_size).collect()
        sample_rows = sample_df.to_dicts()

        return MetricResult(
            value=orphan_count_total,
            details={
                "orphan_count": orphan_count_total,
                "sample_size": len(sample_rows),
                "sample_rows": sample_rows,
                "columns": list(schema.names()),
                "parent_table": parent,
                "parent_column": parent_column,
                "fk_column": column,
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=f"{type(e).__name__}: {str(e)}")


@register(
    description="Measure percentage of parent table values that are referenced by child table (lookup coverage)",
    parameters={
        "column": {
            "type": str,
            "required": True,
            "description": "The foreign key column in the child table",
        },
        "parent": {
            "type": str,
            "required": True,
            "description": "The alias of the parent table from the 'references:' block",
        },
        "parent_column": {
            "type": str,
            "required": True,
            "description": "The primary key column name in the parent table",
        },
        "ignore_nulls": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, null FK values are ignored. Default is True.",
        },
    },
)
def lookup_coverage(
    df: pl.LazyFrame,
    column: str,
    references: dict[str, pl.LazyFrame],
    parent: str,
    parent_column: str,
    ignore_nulls: bool = True,
) -> MetricResult:
    """Measure what percentage of parent table values are actually used by child table.

    This is the reverse of orphan checking - it finds unused/unreferenced parent records.
    Useful for detecting stale dimension table entries or incomplete lookups.

    Example YAML config:
        analysis_tasks:
          - name: check_customer_usage
            dataset: orders
            scope: each_column

            references:
              customers: customers_source

            column_metrics:
              - cols: [customer_id]
                metrics:
                  - name: lookup_coverage
                    parameters:
                      column: customer_id
                      parent: customers
                      parent_column: id
                    threshold:
                      min: 0.8  # Warn if <80% of customers have orders

    Args:
        df: The child table (as LazyFrame)
        column: FK column name in child table
        references: Dict of {alias: LazyFrame} injected by evaluator
        parent: Alias of parent table (from references dict)
        parent_column: PK column name in parent table
        ignore_nulls: Whether to ignore null FK values

    Returns:
        MetricResult with:
          - value: Ratio of parent values that are referenced (0.0 to 1.0)
          - details: used_count, total_parent_count, unused_count, coverage_percentage, sample_unused
    """
    # Validate inputs
    schema = df.collect_schema()
    if column not in schema.names():
        return MetricResult(
            value=None, error=f"FK column '{column}' not found in table"
        )

    if not references:
        return MetricResult(
            value=None,
            error="No references provided. Add 'references:' block to analysis_tasks config.",
        )

    if parent not in references:
        return MetricResult(
            value=None,
            error=f"Parent table '{parent}' not found in references. "
            f"Available: {list(references.keys())}",
        )

    parent_df = references[parent]

    # Validate parent column exists
    parent_schema = parent_df.collect_schema()
    if parent_column not in parent_schema.names():
        return MetricResult(
            value=None,
            error=f"Parent column '{parent_column}' not found in parent table '{parent}'",
        )

    try:
        # Get unique FK values from child
        fk_df = df.select(column)
        if ignore_nulls:
            fk_df = fk_df.drop_nulls()
        fk_values = fk_df.unique()

        # Get all parent values
        parent_values = parent_df.select(pl.col(parent_column)).unique()

        # Anti-join: find parent values NOT in child (unused parent keys)
        unused_parent_keys = parent_values.join(
            fk_values, left_on=parent_column, right_on=column, how="anti"
        )

        # Collect counts
        unused_count = unused_parent_keys.select(pl.count()).collect().item()
        total_parent_count = parent_values.select(pl.count()).collect().item()

        # Calculate coverage
        used_count = total_parent_count - unused_count
        coverage_ratio = (
            used_count / total_parent_count if total_parent_count > 0 else 0.0
        )
        coverage_pct = coverage_ratio * 100

        # Get sample unused values
        sample_unused = []
        if unused_count > 0:
            sample_unused = unused_parent_keys.limit(10).collect().to_series().to_list()

        return MetricResult(
            value=coverage_ratio,
            details={
                "used_count": used_count,
                "total_parent_count": total_parent_count,
                "unused_count": unused_count,
                "coverage_percentage": round(coverage_pct, 2),
                "sample_unused": sample_unused,
                "parent_table": parent,
                "parent_column": parent_column,
                "fk_column": column,
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=f"{type(e).__name__}: {str(e)}")


@register(
    description="Calculate percentage of foreign key column values that are NULL (optional relationship validation)",
    parameters={
        "column": {
            "type": str,
            "required": True,
            "description": "The foreign key column to check for nulls",
        },
    },
)
def foreign_key_null_rate(df: pl.LazyFrame, column: str) -> MetricResult:
    """Calculate percentage of FK column values that are NULL.

    Useful for validating optional vs required relationships. Unlike other cross-table
    metrics, this doesn't need references - it just counts nulls in the FK column.

    Example YAML config:
        analysis_tasks:
          - name: validate_orders
            dataset: orders
            scope: each_column

            column_metrics:
              - cols: [customer_id]
                metrics:
                  - name: foreign_key_null_rate
                    parameters:
                      column: customer_id
                    threshold:
                      max: 0.05  # Fail if >5% nulls (mostly required)

    Args:
        df: The table containing the FK column
        column: FK column name to check

    Returns:
        MetricResult with:
          - value: Ratio of null values (0.0 to 1.0)
          - details: null_count, total_count, null_percentage
    """
    schema = df.collect_schema()
    if column not in schema.names():
        return MetricResult(value=None, error=f"Column '{column}' not found in table")

    try:
        # Count total and null rows
        counts = df.select(
            pl.len().alias("total"), pl.col(column).is_null().sum().alias("nulls")
        ).collect()

        total_count = counts.item(0, "total")
        null_count = counts.item(0, "nulls")

        # Calculate null rate
        null_rate = null_count / total_count if total_count > 0 else 0.0
        null_pct = null_rate * 100

        return MetricResult(
            value=null_rate,
            details={
                "null_count": null_count,
                "total_count": total_count,
                "null_percentage": round(null_pct, 2),
                "fk_column": column,
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=f"{type(e).__name__}: {str(e)}")


# Legacy version using parent_values list (backward compatibility)
@register(
    description="Check referential integrity - count foreign key values that don't exist in the parent table's key column (legacy version)",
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
def referential_integrity_legacy(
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
    description="Check uniqueness of join key columns before joining - validates that keys suitable for joining are unique",
    parameters={
        "columns": {
            "type": list,
            "required": True,
            "description": "List of column names forming the join key (can be single or composite)",
        },
        "side": {
            "type": str,
            "required": False,
            "default": "both",
            "description": "Which side to check: 'left' (current table), 'right' (parent table), or 'both'",
        },
        "parent": {
            "type": str,
            "required": False,
            "default": None,
            "description": "Parent table alias from references (required if side='right' or side='both')",
        },
        "parent_columns": {
            "type": list,
            "required": False,
            "default": None,
            "description": "Column names in parent table (defaults to same as 'columns' if not provided)",
        },
        "threshold": {
            "type": float,
            "required": False,
            "default": 1.0,
            "description": "Minimum uniqueness ratio (1.0 = fully unique, 0.0 = all duplicates)",
        },
    },
)
def join_key_uniqueness(
    df: pl.LazyFrame,
    columns: list[str],
    side: str = "both",
    references: dict[str, pl.LazyFrame] | None = None,
    parent: str | None = None,
    parent_columns: list[str] | None = None,
    threshold: float = 1.0,
) -> MetricResult:
    """Pre-join validation: Check if join keys are unique enough for safe joining.

    This metric helps identify potential join issues before execution:
    - For one-to-one joins: Both sides should have unique keys (ratio ≈ 1.0)
    - For many-to-one joins: Parent side should be unique
    - For many-to-many joins: Lower uniqueness expected

    Returns the uniqueness ratio (unique_count / total_count) for specified side(s).

    Example YAML configs:

    # Check left (child) table only
    - name: join_key_uniqueness
      parameters:
        columns: [order_id]
        side: left
        threshold: 1.0  # Expect fully unique

    # Check right (parent) table only
    - name: join_key_uniqueness
      parameters:
        columns: [customer_id]
        side: right
        parent: customers
        threshold: 1.0

    # Check both sides (composite key)
    - name: join_key_uniqueness
      parameters:
        columns: [region_id, product_id]
        side: both
        parent: product_regions
        threshold: 0.95  # Allow 5% duplicates

    Args:
        df: Current (left/child) table
        columns: Column names forming join key
        side: Which side to check: 'left', 'right', or 'both'
        references: Dict of referenced tables (injected by evaluator)
        parent: Parent table alias (required for 'right' or 'both')
        parent_columns: Columns in parent (defaults to same as columns)
        threshold: Minimum acceptable uniqueness ratio

    Returns:
        MetricResult with:
            - value: Minimum uniqueness ratio across checked sides
            - details: left_uniqueness, right_uniqueness, passed_threshold
    """
    if side not in ("left", "right", "both"):
        return MetricResult(
            value=None,
            error=f"Invalid side '{side}'. Must be 'left', 'right', or 'both'",
        )

    if side in ("right", "both") and (
        not parent or not references or parent not in references
    ):
        return MetricResult(
            value=None,
            error=f"Parent '{parent}' required for side='{side}' but not found in references",
        )

    # Default parent_columns to same as columns if not specified
    if parent_columns is None:
        parent_columns = columns

    try:
        results = {}

        # Check left (current) table uniqueness
        if side in ("left", "both"):
            left_stats = (
                df.select(columns)
                .select(
                    pl.len().alias("total"),
                    pl.struct(columns).n_unique().alias("unique"),
                )
                .collect()
            )

            left_total = left_stats.item(0, "total")
            left_unique = left_stats.item(0, "unique")
            left_ratio = left_unique / left_total if left_total > 0 else 0.0

            results["left_uniqueness"] = {
                "ratio": round(left_ratio, 4),
                "unique_count": left_unique,
                "total_count": left_total,
                "duplicate_count": left_total - left_unique,
            }

        # Check right (parent) table uniqueness
        if side in ("right", "both"):
            parent_df = references[parent]

            right_stats = (
                parent_df.select(parent_columns)
                .select(
                    pl.len().alias("total"),
                    pl.struct(parent_columns).n_unique().alias("unique"),
                )
                .collect()
            )

            right_total = right_stats.item(0, "total")
            right_unique = right_stats.item(0, "unique")
            right_ratio = right_unique / right_total if right_total > 0 else 0.0

            results["right_uniqueness"] = {
                "ratio": round(right_ratio, 4),
                "unique_count": right_unique,
                "total_count": right_total,
                "duplicate_count": right_total - right_unique,
            }

        # Calculate minimum ratio across checked sides
        ratios = []
        if "left_uniqueness" in results:
            ratios.append(results["left_uniqueness"]["ratio"])
        if "right_uniqueness" in results:
            ratios.append(results["right_uniqueness"]["ratio"])

        min_ratio = min(ratios) if ratios else 0.0
        results["passed_threshold"] = min_ratio >= threshold
        results["threshold"] = threshold

        return MetricResult(value=min_ratio, details=results)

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
