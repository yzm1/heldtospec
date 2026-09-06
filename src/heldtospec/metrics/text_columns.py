"""One definition of what counts as a text column, and one coercion.

There were two, and they disagreed. `metrics/string_checks.py` accepted
`(String, Utf8, Categorical)`; `metrics/validity/strings.py` accepted
`(String, Utf8)`. On a Categorical column -- which is what Polars gives you
for a low-cardinality text field, so status codes, country codes and enums --
the two families of text metric behaved differently, and both wrongly:

    string_length_range          value=None, "not a string type (Categorical)"
    leading_trailing_whitespace  value=None, "not a string type (Categorical)"
    encoding_check               MetricError: expected String type, got: cat
    uuid_format                  MetricError: expected String type, got: cat

The second pair is the worse half. Listing `Categorical` in the accepted
dtypes let the column past the guard the guard exists to enforce, and Polars'
`.str` namespace then refused it several lines later -- so a Categorical
column did not skip the check, it failed the run with exit 4.

Listing it was the right intent and the wrong mechanism. A Categorical column
*is* text, and a validation tool that silently skips one is reporting success
on data it never looked at. So the dtype is accepted here and the column is
cast to `String` before it reaches `.str`, which is what the callers needed
all along. `Enum` is included on the same reasoning: it is a text dtype that
`.str` also refuses.
"""

from __future__ import annotations

import logging

import polars as pl

from heldtospec.metric_result import MetricResult

logger = logging.getLogger(__name__)

#: Dtypes a text metric will measure. `pl.String` and `pl.Utf8` are the same
#: object in Polars 1.x; both are listed because both names appear in configs
#: and in this codebase's history.
TEXT_DTYPES: tuple[type[pl.DataType] | pl.DataType, ...] = (
    pl.String,
    pl.Utf8,
    pl.Categorical,
    pl.Enum,
)


def _is_text(dtype: pl.DataType) -> bool:
    """Whether a dtype holds text, by identity rather than by equality.

    `pl.Enum` carries its category list, so `dtype == pl.Enum` is False for
    every actual Enum column and `dtype in TEXT_DTYPES` misses them. The
    parameterised dtypes have to be matched on their base class.
    """
    return isinstance(dtype, (pl.String, pl.Categorical, pl.Enum)) or dtype in (
        pl.String,
        pl.Utf8,
        pl.Categorical,
    )


def resolve_text_column(
    df: pl.LazyFrame, metric_name: str
) -> tuple[str, pl.LazyFrame] | MetricResult:
    """The slice's single text column as `String`, or the result to return.

    Returns the column name together with a frame in which that column is
    `String`, so callers can use `.str` without knowing which text dtype
    arrived. A `MetricResult` is returned instead when there is nothing to
    measure.
    """
    schema = df.collect_schema()
    names = schema.names()
    if not names:
        return MetricResult(value=None, error="No columns in slice - nothing to check.")

    column = names[0]
    dtype = schema[column]

    if dtype == pl.Null:
        return column, df

    if not _is_text(dtype):
        logger.warning(
            "Metric '%s' applied to non-string column '%s' (type: %s). Returning None.",
            metric_name,
            column,
            dtype,
        )
        # `value=None` and no `error`: an `error` fails the run, and at
        # `scope: each_column` a text metric meets a numeric column as a
        # matter of course. A threshold attached to a None is reported as
        # unevaluated rather than silently skipped.
        return MetricResult(
            value=None,
            details={"reason": f"Column '{column}' is not a string type ({dtype})"},
        )

    if isinstance(dtype, (pl.Categorical, pl.Enum)):
        return column, df.with_columns(pl.col(column).cast(pl.String))

    return column, df
