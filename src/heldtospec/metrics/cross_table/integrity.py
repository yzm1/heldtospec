import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register(
    description="Ratio (0-1) of child rows whose FK exists in the parent table",
    input_mode=MetricInputMode.SLICE,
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

    Returns the **ratio of valid child ROWS**, from 0.0 to 1.0. Higher is
    better, so the rule that fits is ``min:`` - `min: 1.0` demands perfect
    integrity.

    See also - six metrics in this module answer versions of "does this foreign
    key point at something", and they do not agree on direction, unit or
    denominator. On one dataset of 10 child rows with 5 orphan rows spanning 2
    distinct orphan values, against a parent of 5 keys of which 4 are used:

    ==================================  ======  ===========================  ======
    metric                              value   counts                       rule
    ==================================  ======  ===========================  ======
    referential_integrity                  0.5  valid ratio of ROWS (0-1)    min:
    orphan_count                             5  orphan ROWS                  max:
    orphan_rows                              5  orphan ROWS (plus a sample)  max:
    referential_integrity_percentage      50.0  orphan % of ROWS (0-100)     max:
    referential_integrity_legacy             2  orphan DISTINCT FK VALUES    max:
    lookup_coverage                        0.8  ratio of PARENT keys used    min:
    ==================================  ======  ===========================  ======

    Note especially that ``details['orphan_percentage']`` is 50.0 here for the
    row-based metrics and 33.33 for ``referential_integrity_legacy``, which
    divides by distinct FK values instead; ``details['orphan_basis']`` names
    which one you are looking at. ``orphan_count`` and ``orphan_rows`` return
    the same number - ``orphan_rows`` adds sample rows.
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
        orphan_count = orphans.select(pl.len()).collect().item()
        total_count = fk_df.select(pl.len()).collect().item()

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
                "orphan_basis": "rows",
                "sample_orphans": sample_orphans,
                "parent_table": parent,
                "parent_column": parent_column,
                "fk_column": column,
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=f"{type(e).__name__}: {str(e)}")


@register(
    description="Count of DISTINCT foreign key values missing from a literal parent list (legacy)",
    input_mode=MetricInputMode.SLICE,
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

    Takes a literal list of parent keys rather than a `references:` table, and
    counts **distinct FK VALUES** rather than rows - the only metric here that
    does. Ten rows carrying the same orphan key count as one.

    Returns an orphan count, so lower is better and the rule is ``max:``;
    `max: 0` demands perfect integrity.

    See also - six metrics in this module answer versions of "does this foreign
    key point at something", and they do not agree on direction, unit or
    denominator. On one dataset of 10 child rows with 5 orphan rows spanning 2
    distinct orphan values, against a parent of 5 keys of which 4 are used:

    ==================================  ======  ===========================  ======
    metric                              value   counts                       rule
    ==================================  ======  ===========================  ======
    referential_integrity                  0.5  valid ratio of ROWS (0-1)    min:
    orphan_count                             5  orphan ROWS                  max:
    orphan_rows                              5  orphan ROWS (plus a sample)  max:
    referential_integrity_percentage      50.0  orphan % of ROWS (0-100)     max:
    referential_integrity_legacy             2  orphan DISTINCT FK VALUES    max:
    lookup_coverage                        0.8  ratio of PARENT keys used    min:
    ==================================  ======  ===========================  ======

    Note especially that ``details['orphan_percentage']`` is 50.0 here for the
    row-based metrics and 33.33 for ``referential_integrity_legacy``, which
    divides by distinct FK values instead; ``details['orphan_basis']`` names
    which one you are looking at. ``orphan_count`` and ``orphan_rows`` return
    the same number - ``orphan_rows`` adds sample rows.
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
                # 33.33 where the row-based metrics say 50.0 on the same
                # data, because this one divides by distinct FK values.
                "orphan_percentage": round(orphan_pct, 2),
                "orphan_basis": "distinct_fk_values",
                "orphan_values": orphan_fks[:10],  # Limit to first 10 for readability
                "parent_values_count": len(parent_set),
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Percentage (0-100) of child rows whose FK is missing from a literal parent list",
    input_mode=MetricInputMode.SLICE,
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

    Takes a literal list of parent keys rather than a `references:` table.
    Returns a **percentage of child ROWS, from 0 to 100** - not a ratio, unlike
    most of its neighbours. Lower is better, so the rule is ``max:``; a
    tolerance of one percent is `max: 1.0`, not `max: 0.01`.

    See also - six metrics in this module answer versions of "does this foreign
    key point at something", and they do not agree on direction, unit or
    denominator. On one dataset of 10 child rows with 5 orphan rows spanning 2
    distinct orphan values, against a parent of 5 keys of which 4 are used:

    ==================================  ======  ===========================  ======
    metric                              value   counts                       rule
    ==================================  ======  ===========================  ======
    referential_integrity                  0.5  valid ratio of ROWS (0-1)    min:
    orphan_count                             5  orphan ROWS                  max:
    orphan_rows                              5  orphan ROWS (plus a sample)  max:
    referential_integrity_percentage      50.0  orphan % of ROWS (0-100)     max:
    referential_integrity_legacy             2  orphan DISTINCT FK VALUES    max:
    lookup_coverage                        0.8  ratio of PARENT keys used    min:
    ==================================  ======  ===========================  ======

    Note especially that ``details['orphan_percentage']`` is 50.0 here for the
    row-based metrics and 33.33 for ``referential_integrity_legacy``, which
    divides by distinct FK values instead; ``details['orphan_basis']`` names
    which one you are looking at. ``orphan_count`` and ``orphan_rows`` return
    the same number - ``orphan_rows`` adds sample rows.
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
        orphan_rows = int(orphan_mask.sum())

        orphan_pct = (orphan_rows / total_rows) * 100

        return MetricResult(
            value=round(orphan_pct, 4),
            details={
                "total_rows": total_rows,
                "orphan_rows": orphan_rows,
                "orphan_percentage": round(orphan_pct, 4),
                "orphan_basis": "rows",
                "parent_values_count": len(parent_set),
            },
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Count foreign key values that don't exist in parent table (orphan rows)",
    input_mode=MetricInputMode.SLICE,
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

    Counts **child ROWS**, not distinct FK values: ten rows carrying the same
    bad key count as ten. Lower is better, so the rule is ``max:``.

    See also - six metrics in this module answer versions of "does this foreign
    key point at something", and they do not agree on direction, unit or
    denominator. On one dataset of 10 child rows with 5 orphan rows spanning 2
    distinct orphan values, against a parent of 5 keys of which 4 are used:

    ==================================  ======  ===========================  ======
    metric                              value   counts                       rule
    ==================================  ======  ===========================  ======
    referential_integrity                  0.5  valid ratio of ROWS (0-1)    min:
    orphan_count                             5  orphan ROWS                  max:
    orphan_rows                              5  orphan ROWS (plus a sample)  max:
    referential_integrity_percentage      50.0  orphan % of ROWS (0-100)     max:
    referential_integrity_legacy             2  orphan DISTINCT FK VALUES    max:
    lookup_coverage                        0.8  ratio of PARENT keys used    min:
    ==================================  ======  ===========================  ======

    Note especially that ``details['orphan_percentage']`` is 50.0 here for the
    row-based metrics and 33.33 for ``referential_integrity_legacy``, which
    divides by distinct FK values instead; ``details['orphan_basis']`` names
    which one you are looking at. ``orphan_count`` and ``orphan_rows`` return
    the same number - ``orphan_rows`` adds sample rows.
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
        orphan_count = orphans.select(pl.len()).collect().item()
        total_count = fk_df.select(pl.len()).collect().item()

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
                "orphan_basis": "rows",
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
    input_mode=MetricInputMode.SLICE,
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

    The value is the **total** orphan ROW count - the same number
    ``orphan_count`` returns - and is computed before ``sample_size`` truncates
    the listing, so raising `sample_size` to see more examples does not move
    the number a threshold is compared against. Lower is better; the rule is
    ``max:``.

    See also - six metrics in this module answer versions of "does this foreign
    key point at something", and they do not agree on direction, unit or
    denominator. On one dataset of 10 child rows with 5 orphan rows spanning 2
    distinct orphan values, against a parent of 5 keys of which 4 are used:

    ==================================  ======  ===========================  ======
    metric                              value   counts                       rule
    ==================================  ======  ===========================  ======
    referential_integrity                  0.5  valid ratio of ROWS (0-1)    min:
    orphan_count                             5  orphan ROWS                  max:
    orphan_rows                              5  orphan ROWS (plus a sample)  max:
    referential_integrity_percentage      50.0  orphan % of ROWS (0-100)     max:
    referential_integrity_legacy             2  orphan DISTINCT FK VALUES    max:
    lookup_coverage                        0.8  ratio of PARENT keys used    min:
    ==================================  ======  ===========================  ======

    Note especially that ``details['orphan_percentage']`` is 50.0 here for the
    row-based metrics and 33.33 for ``referential_integrity_legacy``, which
    divides by distinct FK values instead; ``details['orphan_basis']`` names
    which one you are looking at. ``orphan_count`` and ``orphan_rows`` return
    the same number - ``orphan_rows`` adds sample rows.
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
        orphan_count_total = orphan_rows_df.select(pl.len()).collect().item()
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
    description="Ratio (0-1) of parent table values that are referenced by the child table",
    input_mode=MetricInputMode.SLICE,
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
    """What fraction of the parent table's keys the child actually references.

    Returns a **ratio from 0.0 to 1.0** despite the word "percentage" in its
    registered description, which is corrected to match. The percentage is in
    ``details['coverage_percentage']``. Higher is better, so the rule is
    ``min:`` - and `min: 0.8` means 80%, not `min: 80`.

    See also - six metrics in this module answer versions of "does this foreign
    key point at something", and they do not agree on direction, unit or
    denominator. On one dataset of 10 child rows with 5 orphan rows spanning 2
    distinct orphan values, against a parent of 5 keys of which 4 are used:

    ==================================  ======  ===========================  ======
    metric                              value   counts                       rule
    ==================================  ======  ===========================  ======
    referential_integrity                  0.5  valid ratio of ROWS (0-1)    min:
    orphan_count                             5  orphan ROWS                  max:
    orphan_rows                              5  orphan ROWS (plus a sample)  max:
    referential_integrity_percentage      50.0  orphan % of ROWS (0-100)     max:
    referential_integrity_legacy             2  orphan DISTINCT FK VALUES    max:
    lookup_coverage                        0.8  ratio of PARENT keys used    min:
    ==================================  ======  ===========================  ======

    Note especially that ``details['orphan_percentage']`` is 50.0 here for the
    row-based metrics and 33.33 for ``referential_integrity_legacy``, which
    divides by distinct FK values instead; ``details['orphan_basis']`` names
    which one you are looking at. ``orphan_count`` and ``orphan_rows`` return
    the same number - ``orphan_rows`` adds sample rows.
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
        unused_count = unused_parent_keys.select(pl.len()).collect().item()
        total_parent_count = parent_values.select(pl.len()).collect().item()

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
    description="Ratio (0-1) of foreign key column values that are NULL",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "column": {
            "type": str,
            "required": True,
            "description": "The foreign key column to check for nulls",
        },
    },
)
def foreign_key_null_rate(df: pl.LazyFrame, column: str) -> MetricResult:
    """How much of the FK column is null.

    Returns a **ratio from 0.0 to 1.0**, not a percentage: two nulls in ten
    rows give 0.2, and ``details['null_percentage']`` gives 20.0. Lower is
    usually better, so the rule is ``max:`` - and a five percent tolerance is
    `max: 0.05`, not `max: 5`.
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
