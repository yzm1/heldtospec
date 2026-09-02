import polars as pl

from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register

#: Both metrics here refused a non-string column with an ``error``, and an
#: error fails the run - so one numeric column under ``scope: each_column``,
#: which sends every column to every metric, aborted the whole run. Finding 226
#: settled the shape for the six metrics in ``string_checks.py``: ``value=None``
#: with a warning and **no error**, because meeting the wrong dtype there is
#: ordinary rather than exceptional.
STRING_DTYPES = (pl.String, pl.Utf8)


def _text_column(
    df: pl.LazyFrame, metric_name: str
) -> tuple[str | None, MetricResult | None]:
    """The single text column of a slice, or the result to return instead."""
    schema = df.collect_schema()
    names = schema.names()
    if not names:
        return None, MetricResult(
            value=None, error="No columns in slice - nothing to check."
        )
    column = names[0]
    dtype = schema[column]
    if dtype not in STRING_DTYPES and dtype != pl.Null:
        logger.warning(
            "Metric '%s' applied to non-string column '%s' (type: %s). Returning None.",
            metric_name,
            column,
            dtype,
        )
        return None, MetricResult(
            value=None,
            details={"reason": f"Column '{column}' is not a string type ({dtype})"},
        )
    return column, None


@register(
    description="Count of strings whose length falls outside [min_length, max_length]",
    parameters={
        "min_length": {
            "type": int,
            "required": False,
            "default": None,
            "description": "Inclusive minimum length in characters.",
        },
        "max_length": {
            "type": int,
            "required": False,
            "default": None,
            "description": (
                "Inclusive maximum length in characters. At least one of "
                "min_length or max_length is required; with neither, there is "
                "no range to check."
            ),
        },
    },
)
class StringLengthRange:
    """Count of strings whose length falls outside [min_length, max_length]. ``max: 0``.

    Lengths are counted in **characters**, not bytes. At least one bound is
    required: with neither, the metric used to return 0 - "nothing is out of
    range" for a range that was never given - so a config naming the metric and
    forgetting the bounds passed unconditionally. That is the same shape as
    `value_range` in `ranges.py` (Finding 246).

    Neither parameter was registered, so `heldtospec plugins list` showed no
    arguments for a metric that has two.

    Both metrics here are **counts of offending rows**, so lower is better and
    the rule is ``max: 0``. Nulls are skipped - a null is not a string of the
    wrong length, and `str.contains` returns null for a null, which drops the
    row from the filter.

    `string_length_range` is one of the six metrics in the IC-65 table; see the
    full version on `range_check` in `ranges.py`. In short: it counts values
    **outside** the length bounds (``max:``) while `regex_match` next door
    reports the **percentage matching** (``min:``), and `column_min_length` /
    `column_max_length` in `basic_stats.py` report the lengths themselves.
    All four count characters, not bytes (Finding 196).
    """

    name = "string_length_range"

    def __call__(
        self,
        df: pl.LazyFrame,
        min_length: int | None = None,
        max_length: int | None = None,
    ) -> MetricResult:
        if min_length is None and max_length is None:
            return MetricResult(
                value=None,
                error=(
                    "string_length_range needs at least one of min_length or "
                    "max_length; with neither there is no range to check."
                ),
            )

        col_name, refusal = _text_column(df, self.name)
        if refusal is not None:
            return refusal
        assert col_name is not None

        try:
            condition: pl.Expr | None = None
            str_len = pl.col(col_name).str.len_chars()

            if min_length is not None:
                min_cond = str_len < min_length
                condition = min_cond

            if max_length is not None:
                max_cond = str_len > max_length
                condition = (
                    (condition | max_cond) if condition is not None else max_cond
                )

            # `condition` cannot be None here - the no-bounds case returned
            # above - so the old `return MetricResult(value=0)` fallback is
            # gone with it.
            assert condition is not None
            invalid_count = df.filter(condition).select(pl.len()).collect().item()
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


@register(
    description="Count of strings with leading or trailing whitespace",
)
class LeadingTrailingWhitespace:
    """Count of strings with leading or trailing whitespace. ``max: 0``.

    "Trailing" means the end of the **value**, not the end of a line: `"a \nb"`
    has a space before its newline and does not count, while `"b\n"` does. Tabs
    and newlines count as whitespace; an empty string does not.

    Both metrics here are **counts of offending rows**, so lower is better and
    the rule is ``max: 0``. Nulls are skipped - a null is not a string of the
    wrong length, and `str.contains` returns null for a null, which drops the
    row from the filter.

    `string_length_range` is one of the six metrics in the IC-65 table; see the
    full version on `range_check` in `ranges.py`. In short: it counts values
    **outside** the length bounds (``max:``) while `regex_match` next door
    reports the **percentage matching** (``min:``), and `column_min_length` /
    `column_max_length` in `basic_stats.py` report the lengths themselves.
    All four count characters, not bytes (Finding 196).
    """

    name = "leading_trailing_whitespace"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        col_name, refusal = _text_column(df, self.name)
        if refusal is not None:
            return refusal
        assert col_name is not None

        try:
            # Regex for leading whitespace: ^\s
            # Regex for trailing whitespace: \s$
            # We want to count if EITHER matches
            pattern = r"^\s|\s$"
            invalid_count = (
                df.filter(pl.col(col_name).str.contains(pattern))
                .select(pl.len())
                .collect()
                .item()
            )

            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))
