import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import MetricCategory, register


@register(
    description="Check uniqueness of specified key columns (primary key constraint)",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "columns": {
            "type": list,
            "required": True,
            "description": "List of column names forming the key",
        }
    },
)
def unique_key_check(df: pl.LazyFrame, columns: list) -> MetricResult:
    """Percentage of rows whose key combination is unique. ``min: 100``.

    100.0 means every non-null key appears once; lower means duplicates, so
    higher is better. Rows with a null in any key column are dropped first -
    a null key is not a key.

    A slice with no usable rows returns `None` rather than 100.0. Claiming
    perfect uniqueness about a table with no keys passes a `min: 100` gate on
    nothing, and this file answered that three different ways: 100.0 for
    all-null keys, 100.0 for an empty frame, and `None` with only a warning
    for a missing column.

    Compare `primary_key_valid` in `table_checks.py`, which answers the same
    question as a **count of offending rows** where 0 is good and the rule is
    ``max: 0``.

    Args:
        df: LazyFrame with multiple columns.
        columns: List of column names forming the key.

    Returns:
        Percentage of unique key combinations (100.0 = perfect uniqueness).

    Raises:
        ValueError: if columns list is empty.
    """
    if not columns:
        raise ValueError("unique_key_check: 'columns' parameter cannot be empty")

    schema = df.collect_schema()
    schema_names = schema.names()

    # Check all columns exist
    missing = [col for col in columns if col not in schema_names]
    if missing:
        logger.warning(
            f"unique_key_check: columns {missing} not found in schema. Returning None."
        )
        return MetricResult(
            value=None, error=f"Key columns not found in schema: {missing}"
        )

    # Collect and drop nulls in key columns
    data = df.select(columns).collect()
    non_null_key_data = data.drop_nulls(subset=columns)

    rows_with_keys = len(non_null_key_data)
    if rows_with_keys == 0:
        # Was 100.0 - "perfect uniqueness" about a slice with no keys in it,
        # which passes a `min: 100` gate on nothing.
        return MetricResult(
            value=None,
            error="No rows with a non-null key - nothing to check.",
            details={"rows_with_keys": 0},
        )

    unique_keys = non_null_key_data.unique(subset=columns).height

    return MetricResult(value=(unique_keys / rows_with_keys) * 100.0)


#: The evaluation modes `expr_check` accepts. Named because the set was written
#: out three times -- in the parameter description, in the check below and in
#: its error message -- with a fourth copy parametrising
#: `test_every_documented_mode_is_accepted`. A new mode had to be added in four
#: places in step for the test to keep covering what its name claims.
EVALUATION_MODES = ("boolean", "scalar", "auto")


@register(
    category=MetricCategory.VALIDITY,
    description="Evaluates a Polars expression on the DataFrame.",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "expression": {
            "type": str,
            "required": True,
            "description": "Polars expression string",
        },
        "mode": {
            "type": str,
            "required": False,
            "default": "auto",
            "description": (
                "Evaluation mode: 'boolean', 'scalar', or 'auto'. Anything "
                "else is an error - it used to fall through to 'auto', so "
                "'bool', 'Boolean' and 'nonsense' all silently changed the "
                "semantics."
            ),
        },
    },
)
def expr_check(df: pl.LazyFrame, expression: str, mode: str = "auto") -> MetricResult:
    """Evaluate a SQL-style expression against the slice.

    Modes:

    - ``boolean``: the expression returns a boolean column, and the value is
      the **percentage of rows that are True**, 0-100, higher better
      (``min:``). **Nulls count against you**: a row whose expression is null
      is not True, so it lands in the denominator and not the numerator.
      `[1, None, 3, None]` against `a > 0` scores 50.0 even though both
      non-null values pass. `details` reports `passed`, `total` and
      `null_count` so the split is visible.
    - ``scalar``: the expression returns one value, and that value *is* the
      metric value. Its meaning, range and direction are whatever the
      expression computes, so the rule depends entirely on what you wrote.
    - ``auto``: boolean when the expression yields a boolean column, scalar
      when it collapses a multi-row slice to one row.

    ``auto`` used to decide by `preview.height == 1`, which is ambiguous on a
    one-row slice - an aggregation and a plain column look identical - and it
    guessed scalar::

        one-row frame,   expression 'a'  ->  7      (read as a scalar)
        three-row frame, expression 'a'  ->  error

    so the same expression meant different things depending on how many rows
    the slice happened to have. A genuinely ambiguous slice is an error naming
    the ambiguity now, rather than a guess.
    """
    if mode not in EVALUATION_MODES:
        return MetricResult(
            value=None,
            error=(
                f"Unknown mode {mode!r}. Expected one of: "
                f"{', '.join(EVALUATION_MODES)}."
            ),
        )

    try:
        expr = pl.sql_expr(expression)
    except Exception as e:
        return MetricResult(value=None, error=f"Invalid expression syntax: {e}")

    try:
        if mode == "boolean":
            # Calculate percentage of True
            stats = df.select(
                [
                    expr.sum().alias("passed"),
                    # `pl.len()`: `pl.count()` has been deprecated since Polars
                    # 0.20.5 and warned on every call. This was the last one in
                    # the codebase.
                    pl.len().alias("total"),
                    expr.is_null().sum().alias("nulls"),
                ]
            ).collect()

            passed = stats["passed"][0]
            total = stats["total"][0]
            null_count = stats["nulls"][0] or 0

            if total == 0:
                return MetricResult(
                    value=None,
                    error="No rows to evaluate the expression against.",
                    details={"passed": 0, "total": 0, "null_count": 0},
                )

            # Handle case where passed is None (e.g. all nulls?)
            if passed is None:
                passed = 0

            value = (passed / total) * 100.0
            return MetricResult(
                value=value,
                details={
                    "passed": passed,
                    "total": total,
                    # Rows where the expression was null. They sit in `total`
                    # and not in `passed`, so they count as failures.
                    "null_count": null_count,
                },
            )

        elif mode == "scalar":
            res = df.select(expr).collect()
            if res.is_empty():
                return MetricResult(
                    value=None, error="Expression returned empty result"
                )
            val = res.item(0, 0)
            return MetricResult(value=val)

        else:  # auto
            preview = df.select(expr).limit(2).collect()

            if preview.height == 0:
                return MetricResult(
                    value=None, error="No rows to evaluate the expression against."
                )

            dtype = preview.dtypes[0]
            if dtype == pl.Boolean:
                # A boolean result is unambiguous: a column of them is a
                # per-row check, and a scalar one (e.g. "AVG(a) > 5") is the
                # same check over a single row.
                return expr_check(df, expression, mode="boolean")

            # Not boolean: it is a scalar only if the expression collapsed the
            # slice. Comparing against the real row count is what decides that;
            # `preview.height == 1` cannot, because on a one-row slice an
            # aggregation and a plain column look identical. The comment that
            # justified the guess said "checking df length is expensive";
            # measured on a 2M-row Parquet scan, `select(pl.len()).collect()`
            # takes 0.6ms - less than the limit(2) preview just above.
            row_count = df.select(pl.len()).collect().item()

            if row_count > 1 and preview.height == 1:
                return expr_check(df, expression, mode="scalar")

            if row_count == 1:
                return MetricResult(
                    value=None,
                    error=(
                        f"Cannot infer mode: the slice has one row, so a "
                        f"{dtype} aggregation and a {dtype} column are "
                        "indistinguishable. Set mode='scalar' or "
                        "mode='boolean'."
                    ),
                )

            return MetricResult(
                value=None,
                error=f"Expression returned non-boolean column of type {dtype}. Use mode='scalar' for aggregations.",
            )

    except Exception as e:
        logger.error(f"Error in expr_check: {e}")
        return MetricResult(value=None, error=str(e))
