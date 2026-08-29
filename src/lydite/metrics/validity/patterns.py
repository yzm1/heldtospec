import polars as pl

from lydite.log import logger
from lydite.metric_result import MetricResult
from lydite.registry import register


@register(
    description="Check percentage of values matching regex pattern",
    parameters={
        "pattern": {
            "type": str,
            "required": True,
            "description": "Regex pattern to match against values",
        },
        "case_sensitive": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "Whether matching is case-sensitive",
        },
    },
)
def regex_match(
    df_slice: pl.LazyFrame, pattern: str, case_sensitive: bool = True
) -> MetricResult:
    """Percentage of non-null values matching a regex. ``min:``.

    **Searches, it does not fullmatch.** An unanchored pattern matches a
    substring, so `[0-9]{3}` scores 100.0 against `"abc1234567"`. Anchor with
    `^...$` for a whole-value match.

    **Nulls are skipped**, not counted as failures: the denominator is the
    non-null values only. That differs from `expr_check`, where a null result
    counts against you.

    **Non-string columns are matched against `str(value)`** rather than
    refused, so an Int64 column scores 100.0 against `^[0-9]+$` and a Date
    column scores 100.0 against `^2024`. Its neighbour
    `date_format_consistency` refuses a non-String column instead. The
    coercion is kept because matching the text form of a date or number is a
    real use, and `details['dtype']` records what was actually matched
    against.

    **Python's `re`, not Polars' regex.** The column is collected and matched
    in a Python loop, which is about six times slower than
    `pl.col(...).str.contains(...)` (0.066s against 0.011s over 300k rows) -
    but Polars' Rust regex rejects lookahead, backreferences and named
    backreferences, all of which work here today::

        '^(?=.*[0-9]).+$'   python re: 1 match   polars: regex parse error
        '(abc)\\1'           python re: 1 match   polars: regex parse error

    so switching would break patterns that work. The cost is the price of the
    dialect.

    **That dialect also buys catastrophic backtracking.** Polars' Rust regex
    is linear in the input; Python's `re` is not, so a pattern like
    `^(a+)+$` against a non-matching string costs 4x per two added
    characters -- measured through this metric on one row: 0.118s at 22
    characters, 0.470s at 24, 1.903s at 26, 7.606s at 28. A 41-character
    value takes hours.

    `--timeout` does not save you here. It is cooperative (see
    `TimeoutContext`) and is checked *between* metrics, so it fires
    correctly across a multi-metric run but cannot interrupt one match in
    progress: a single metric with `--timeout 3` was measured exiting 0
    after 9 seconds. Nor can SIGTERM -- `re` does not yield to signals
    mid-match, so `timeout 90` fails to kill the process too.

    The pattern comes from the config and the values come from the data, so
    treat both as trusted input. Bounding this properly needs a design
    decision -- a length cap, a pattern-complexity guard, or running metrics
    somewhere killable -- rather than a change here.

    Both metrics here return a **percentage from 0 to 100** where higher is
    better, so the rule is ``min:``. They disagreed about a slice with nothing
    in it: `regex_match` returned **0.0** and `date_format_consistency`
    returned **100.0**, so on the same all-null column one said every value was
    wrong and the other said every value was right, and `min: 100` failed one
    and passed the other. Both return `None` with an error now.

    `regex_match` is also one of four metrics whose directions differ across
    the package - see the table on `range_check` in
    `metrics/validity/ranges.py`.

    Args:
        df_slice: LazyFrame containing single column to check
        pattern: Regex pattern to match
        case_sensitive: Whether to perform case-sensitive matching

    Returns:
        Percentage of non-null values matching pattern (0-100)
    """
    import re

    schema = df_slice.collect_schema()
    names = schema.names()
    if not names:
        # `names()[0]` raised IndexError here - an unhandled crash rather than
        # a metric result.
        return MetricResult(value=None, error="No columns in slice - nothing to check.")
    col_name = names[0]

    # Compile pattern
    #
    # Warnings are suppressed for the compile itself so this metric's error
    # contract does not depend on the embedding process's warning filters. A
    # pattern can warn *and then* fail: `re.compile("[[")` emits
    # `FutureWarning: Possible nested set` before raising `PatternError`. Under
    # `-W error` - which this project's own test suite uses, and which is a
    # reasonable CI setting - the warning was raised first, so callers got a
    # bare `FutureWarning` instead of the documented
    # `ValueError: Invalid regex pattern '[[': unterminated character set`.
    # The pattern is the user's, and what is wrong with it is what they need
    # told.
    import warnings

    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            compiled_pattern = re.compile(pattern, flags)
    except re.error as e:
        raise ValueError(f"Invalid regex pattern '{pattern}': {e}") from e

    # Collect data
    data = df_slice.select(col_name).collect()
    values = data[col_name].to_list()

    # Filter out nulls
    non_null_values = [v for v in values if v is not None]
    if not non_null_values:
        # Was 0.0 - "no value matched" about a column with no values, the
        # worst possible score for having nothing to say. Its neighbour
        # returned 100.0 for the same situation.
        return MetricResult(
            value=None,
            error="No non-null values to match against.",
            details={"matched": 0, "checked": 0, "dtype": str(schema[col_name])},
        )

    # Count matches
    matches = sum(1 for v in non_null_values if compiled_pattern.search(str(v)))

    percentage = (matches / len(non_null_values)) * 100
    return MetricResult(
        value=round(percentage, 2),
        details={
            "matched": matches,
            "checked": len(non_null_values),
            # Non-string columns are matched against `str(value)`; this says
            # what was actually being matched.
            "dtype": str(schema[col_name]),
        },
    )


@register(
    description="Check if string values match a specific date/time format",
    parameters={
        "format": {
            "type": str,
            "required": True,
            "description": "Date/time format string (e.g. '%Y-%m-%d')",
        },
    },
)
def date_format_consistency(df: pl.LazyFrame, format: str) -> MetricResult:
    """Percentage of non-null strings parseable with the given format. ``min:``.

    **Nulls are skipped**, not counted as failures. A non-String column is
    refused with `None` and a warning rather than coerced - unlike its
    neighbour `regex_match`, which matches `str(value)`.

    Both metrics here return a **percentage from 0 to 100** where higher is
    better, so the rule is ``min:``. They disagreed about a slice with nothing
    in it: `regex_match` returned **0.0** and `date_format_consistency`
    returned **100.0**, so on the same all-null column one said every value was
    wrong and the other said every value was right, and `min: 100` failed one
    and passed the other. Both return `None` with an error now.

    `regex_match` is also one of four metrics whose directions differ across
    the package - see the table on `range_check` in
    `metrics/validity/ranges.py`.

    Args:
        df: LazyFrame containing a single string column.
        format: Date/time format string (e.g. '%Y-%m-%d').

    Returns:
        Percentage of non-null values that match the format.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns in slice - nothing to check.")

    col_name = col_names[0]
    col_type = schema[col_name]

    if col_type != pl.String:
        logger.warning(
            f"date_format_consistency: applied to non-String column '{col_name}' ({col_type}). Returning None."
        )
        return MetricResult(value=None)

    try:
        # Use str.to_datetime(format, strict=False) to check validity.
        # It returns null if parsing fails.

        stats = df.select(
            [
                pl.col(col_name).is_not_null().sum().alias("total_count"),
                pl.col(col_name)
                .filter(pl.col(col_name).is_not_null())
                .str.to_datetime(format=format, strict=False)
                .is_not_null()
                .sum()
                .alias("valid_count"),
            ]
        ).collect()

        total_count = stats["total_count"][0]
        valid_count = stats["valid_count"][0]

        if total_count == 0:
            # Was 100.0 - "every value matches the format" about a column with
            # no values, which passes a `min: 100` gate on nothing.
            return MetricResult(
                value=None,
                error="No non-null values to check against the format.",
                details={"valid_count": 0, "total_count": 0},
            )

        return MetricResult(
            value=(valid_count / total_count) * 100.0,
            details={"valid_count": valid_count, "total_count": total_count},
        )

    except Exception as e:
        logger.error(f"Error calculating date_format_consistency: {e}")
        return MetricResult(value=None, error=str(e))
