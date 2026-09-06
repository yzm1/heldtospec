import polars as pl

from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register(
    description="Check percentage of values within an inclusive numeric range",
    parameters={
        "min": {
            "type": float,
            "required": True,
            "description": "Inclusive minimum bound",
        },
        "max": {
            "type": float,
            "required": True,
            "description": "Inclusive maximum bound",
        },
    },
)
def range_check(df_slice: pl.LazyFrame, min: float, max: float) -> MetricResult:
    """Percentage of non-null values within [min, max] inclusive. ``min:``.

    Higher is better - 100.0 means every non-null value is inside the range.
    **Nulls are skipped**, not counted as failures: the denominator is the
    non-null values.

    Contrast `value_range` immediately below, which answers the same question
    as a **count of rows outside** the range, where lower is better.

    Six metrics across this package answer "is this value acceptable", and they
    do not agree on unit or direction. Measured on one dataset - five numbers
    of which three lie inside [1, 10], and three strings of which two are 1-5
    characters and one matches ``^a+$``:

    ==========================  =======  ==========================  ======
    metric                      value    counts                      rule
    ==========================  =======  ==========================  ======
    range_check                    60.0  % of non-null INSIDE        min:
    value_range                       2  rows OUTSIDE                max:
    numeric_precision             100.0  % within the decimal limit  min:
    monotonic_check                   0  rows VIOLATING the order    max:
    string_length_range               1  values OUTSIDE the lengths  max:
    regex_match                   33.33  % MATCHING                  min:
    ==========================  =======  ==========================  ======

    `range_check` and `value_range` are the sharp pair: same file, same job,
    opposite directions, and different parameter names - ``min``/``max``
    against ``min_value``/``max_value``. Reaching for one by analogy with the
    other gives a threshold pointing the wrong way, which is silent. None of
    the six takes a ``column`` argument; the slice *is* the column.

    Nothing here changes any of those values - flipping one would move every
    threshold already written against it. The contract is written down instead,
    and pinned by tests.
    """

    schema = df_slice.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns in slice - nothing to check.")

    col_name = col_names[0]
    if col_name not in schema or not schema[col_name].is_numeric():
        logger.warning(
            f"Metric 'range_check' applied to non-numeric/missing column '{col_name}'."
        )
        return MetricResult(value=None)

    if min > max:
        raise ValueError(f"Invalid range: min ({min}) > max ({max})")

    stats = df_slice.select(
        [
            pl.col(col_name).is_not_null().sum().alias("non_null_count"),
            (
                pl.col(col_name)
                .is_not_null()
                .and_(pl.col(col_name) >= min)
                .and_(pl.col(col_name) <= max)
            )
            .sum()
            .alias("in_range_count"),
        ]
    ).collect()

    non_null_count = stats.item(0, "non_null_count")
    in_range_count = stats.item(0, "in_range_count")

    if non_null_count == 0:
        # A percentage over an empty denominator is undefined, and 100.0 was a
        # claim - "every value is in range" about a column with no values,
        # which passes a `min: 100` gate on nothing. A *count* metric may
        # honestly return 0 for the same input, and `value_range` below does;
        # a percentage may not.
        return MetricResult(
            value=None,
            error="No non-null values to check against the range.",
            details={"non_null_count": 0, "in_range_count": 0},
        )

    return MetricResult(
        value=(in_range_count / non_null_count) * 100.0,
        details={
            "non_null_count": non_null_count,
            "in_range_count": in_range_count,
        },
    )


@register
class ValueRange:
    """Count of rows falling OUTSIDE [min_value, max_value]. ``max: 0``.

    Lower is better - 0 means nothing is out of range. **Nulls are skipped**:
    a comparison against null is null, so a missing value is neither inside nor
    outside. Supports numeric and temporal columns.

    Contrast `range_check` immediately above, which answers the same question
    as a **percentage of values inside**, where higher is better, and which
    spells its bounds ``min``/``max`` rather than ``min_value``/``max_value``.

    At least one bound is required. With neither, the metric used to return 0 -
    "nothing is out of range" for a check with no range - so a config that
    named the metric and forgot the bounds passed unconditionally.

    Six metrics across this package answer "is this value acceptable", and they
    do not agree on unit or direction. Measured on one dataset - five numbers
    of which three lie inside [1, 10], and three strings of which two are 1-5
    characters and one matches ``^a+$``:

    ==========================  =======  ==========================  ======
    metric                      value    counts                      rule
    ==========================  =======  ==========================  ======
    range_check                    60.0  % of non-null INSIDE        min:
    value_range                       2  rows OUTSIDE                max:
    numeric_precision             100.0  % within the decimal limit  min:
    monotonic_check                   0  rows VIOLATING the order    max:
    string_length_range               1  values OUTSIDE the lengths  max:
    regex_match                   33.33  % MATCHING                  min:
    ==========================  =======  ==========================  ======

    `range_check` and `value_range` are the sharp pair: same file, same job,
    opposite directions, and different parameter names - ``min``/``max``
    against ``min_value``/``max_value``. Reaching for one by analogy with the
    other gives a threshold pointing the wrong way, which is silent. None of
    the six takes a ``column`` argument; the slice *is* the column.

    Nothing here changes any of those values - flipping one would move every
    threshold already written against it. The contract is written down instead,
    and pinned by tests.
    """

    name = "value_range"

    def __call__(
        self,
        df: pl.LazyFrame,
        min_value: int | float | str | None = None,
        max_value: int | float | str | None = None,
    ) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        try:
            # Build the filter condition for INVALID values
            condition = None

            if min_value is not None:
                # If value < min_value, it's invalid
                min_cond = pl.col(col_name) < min_value
                condition = min_cond

            if max_value is not None:
                # If value > max_value, it's invalid
                max_cond = pl.col(col_name) > max_value
                condition = (
                    (condition | max_cond) if condition is not None else max_cond
                )

            if condition is None:
                # Was `return MetricResult(value=0)` - zero violations of a
                # constraint that was never stated. A `max: 0` gate on it
                # passed no matter what the data held.
                return MetricResult(
                    value=None,
                    error=(
                        "value_range needs at least one of min_value or "
                        "max_value; with neither there is no range to check."
                    ),
                )

            # Count rows where condition is true
            invalid_count = df.filter(condition).select(pl.len()).collect().item()
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


@register(
    description="Check percentage of values respecting decimal precision limit",
    parameters={
        "decimals": {
            "type": int,
            "required": False,
            "default": 2,
            "description": "Maximum number of decimal places allowed",
        }
    },
)
def numeric_precision(df: pl.LazyFrame, decimals: int = 2) -> MetricResult:
    """Percentage of non-null values with at most `decimals` decimal places. ``min:``.

    Higher is better. **Nulls are skipped.** A non-numeric column returns
    `None` with a warning rather than aborting the run.

    Six metrics across this package answer "is this value acceptable", and they
    do not agree on unit or direction. Measured on one dataset - five numbers
    of which three lie inside [1, 10], and three strings of which two are 1-5
    characters and one matches ``^a+$``:

    ==========================  =======  ==========================  ======
    metric                      value    counts                      rule
    ==========================  =======  ==========================  ======
    range_check                    60.0  % of non-null INSIDE        min:
    value_range                       2  rows OUTSIDE                max:
    numeric_precision             100.0  % within the decimal limit  min:
    monotonic_check                   0  rows VIOLATING the order    max:
    string_length_range               1  values OUTSIDE the lengths  max:
    regex_match                   33.33  % MATCHING                  min:
    ==========================  =======  ==========================  ======

    `range_check` and `value_range` are the sharp pair: same file, same job,
    opposite directions, and different parameter names - ``min``/``max``
    against ``min_value``/``max_value``. Reaching for one by analogy with the
    other gives a threshold pointing the wrong way, which is silent. None of
    the six takes a ``column`` argument; the slice *is* the column.

    Nothing here changes any of those values - flipping one would move every
    threshold already written against it. The contract is written down instead,
    and pinned by tests.

    Args:
        df: LazyFrame containing a single column.
        decimals: Maximum number of decimal places allowed.

    Returns:
        Percentage of values with at most `decimals` decimal places.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns in slice - nothing to check.")

    col_name = col_names[0]
    col_type = schema[col_name]

    if not col_type.is_numeric():
        logger.warning(
            f"numeric_precision: applied to non-numeric column '{col_name}'. Returning None."
        )
        return MetricResult(value=None)

    # NaN is a value here, and it is not a precise one.
    #
    # Polars evaluates `NaN == NaN` as True and reports `is_not_null()` as True
    # for NaN, so a NaN landed in the denominator *and* passed the equality
    # test. A column of nothing but NaN therefore reported 100.0 -- perfect
    # precision -- and sailed through a `min: 100` gate:
    #
    #     numeric_precision(LazyFrame({"c": [nan, nan]}), decimals=2) -> 100.0
    #
    # Its sibling in this file already treats NaN as a value that fails:
    # `range_check` on `[1.0, nan, 3.0]` returns 66.67 and on all-NaN returns
    # 0.0. Two metrics in one file disagreeing about what NaN is worth is the
    # kind of gap that only shows on the day the data goes bad, which is the
    # day these gates exist for. NaN now fails the precision check, so the two
    # agree on the same frame.
    is_precise = (
        pl.col(col_name).is_not_null()
        & pl.col(col_name).is_not_nan()
        & (pl.col(col_name) == pl.col(col_name).round(decimals))
    )
    stats = df.select(
        [
            pl.col(col_name).is_not_null().sum().alias("total_count"),
            pl.col(col_name).filter(is_precise).count().alias("valid_count"),
        ]
    ).collect()

    total_count = stats.item(0, "total_count")
    valid_count = stats.item(0, "valid_count")

    if total_count == 0:
        # As in `range_check`: a percentage over an empty denominator is
        # undefined, and 100.0 passed a `min: 100` gate on nothing.
        return MetricResult(
            value=None,
            error="No non-null values to check the precision of.",
            details={"total_count": 0, "valid_count": 0},
        )

    return MetricResult(
        value=(valid_count / total_count) * 100.0,
        details={"total_count": total_count, "valid_count": valid_count},
    )


@register(
    description="Check if column values are monotonically increasing or decreasing",
    parameters={
        "direction": {
            "type": str,
            "required": False,
            "default": "increasing",
            "description": "Direction of monotonicity: 'increasing' or 'decreasing'",
        },
        "strict": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, values must be strictly increasing/decreasing (no duplicates).",
        },
    },
)
def monotonic_check(
    df: pl.LazyFrame, direction: str = "increasing", strict: bool = True
) -> MetricResult:
    """Count of rows violating the monotonicity constraint. ``max: 0``.

    Lower is better. The first row is always valid, because its diff is null
    and a null comparison drops the row from the filter - so a single-row slice
    scores 0.

    **The physical row order decides the answer.** Polars does not guarantee an
    order unless the frame is sorted, so this metric reads whatever order the
    slice happens to arrive in. Sort the source, or use a scope that orders it,
    if the answer is to mean anything.

    `direction` is validated: anything other than 'increasing' or 'decreasing'
    is an error rather than a silent default.

    Six metrics across this package answer "is this value acceptable", and they
    do not agree on unit or direction. Measured on one dataset - five numbers
    of which three lie inside [1, 10], and three strings of which two are 1-5
    characters and one matches ``^a+$``:

    ==========================  =======  ==========================  ======
    metric                      value    counts                      rule
    ==========================  =======  ==========================  ======
    range_check                    60.0  % of non-null INSIDE        min:
    value_range                       2  rows OUTSIDE                max:
    numeric_precision             100.0  % within the decimal limit  min:
    monotonic_check                   0  rows VIOLATING the order    max:
    string_length_range               1  values OUTSIDE the lengths  max:
    regex_match                   33.33  % MATCHING                  min:
    ==========================  =======  ==========================  ======

    `range_check` and `value_range` are the sharp pair: same file, same job,
    opposite directions, and different parameter names - ``min``/``max``
    against ``min_value``/``max_value``. Reaching for one by analogy with the
    other gives a threshold pointing the wrong way, which is silent. None of
    the six takes a ``column`` argument; the slice *is* the column.

    Nothing here changes any of those values - flipping one would move every
    threshold already written against it. The contract is written down instead,
    and pinned by tests.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns in DataFrame")

    col_name = col_names[0]

    try:
        # `diff` works on the physical order, which is what this metric means
        # to check - see the note in the docstring about ordering.
        diff_expr = pl.col(col_name).diff()

        condition = None
        if direction == "increasing":
            # Violation: diff <= 0 if strict, else diff < 0
            condition = (diff_expr <= 0) if strict else (diff_expr < 0)
        elif direction == "decreasing":
            # Violation: diff >= 0 if strict, else diff > 0
            condition = (diff_expr >= 0) if strict else (diff_expr > 0)
        else:
            return MetricResult(value=None, error=f"Invalid direction: {direction}")

        # Filter where condition is true
        # Note: diff() returns null for first element. Comparison with null is null (false-y in filter usually, or null).
        # We want to ignore the first element (null diff).
        # Polars: (null <= 0) is null. filter(null) drops the row.
        # So we are good.

        invalid_count = df.filter(condition).select(pl.len()).collect().item()

        return MetricResult(value=invalid_count)

    except Exception as e:
        logger.error(f"Error calculating monotonic_check for {col_name}: {e}")
        return MetricResult(value=None, error=str(e))
