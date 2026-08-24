from datetime import date, datetime, timezone
from typing import Union

import polars as pl

from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import register

#: Column types this metric can compare against a reference date.
TEMPORAL_DTYPES = (pl.Date, pl.Datetime)


def _coerce_reference(
    reference_date: str | datetime | date | None,
    col_type: pl.DataType,
) -> tuple[datetime | date | None, str | None]:
    """The reference value to compare against, or an error message.

    Two things used to go wrong here. A **string** reference - which is what a
    YAML config naturally produces, and which the signature accepts - was
    passed straight to Polars::

        reference_date='2500-01-01'
        -> cannot compare 'date/datetime/time' to a string value

    The comment above that line read "If string provided, let Polars handle
    comparison or parse it?" - it does not. And the default `datetime.now()` is
    **naive**, so a timezone-aware column could not be compared at all::

        tz-aware Datetime column, default reference
        -> could not evaluate '>' comparison between series 't' of dtype:
           Datetime('us', 'UTC') and series 'literal' of dtype: Datetime('us')

    Both failures surfaced as an `error`, which fails the run.
    """
    is_aware = isinstance(col_type, pl.Datetime) and col_type.time_zone is not None

    if reference_date is None:
        moment = datetime.now(timezone.utc) if is_aware else datetime.now()
        return (moment.date() if col_type == pl.Date else moment), None

    if isinstance(reference_date, str):
        try:
            parsed: datetime | date = datetime.fromisoformat(
                reference_date.replace("Z", "+00:00")
            )
        except ValueError:
            return None, (
                f"Could not parse reference_date {reference_date!r} as an ISO 8601 "
                "date or datetime."
            )
        if col_type == pl.Date:
            return (parsed.date() if isinstance(parsed, datetime) else parsed), None
        reference_date = parsed

    if isinstance(reference_date, datetime):
        # Match the column's awareness, or Polars refuses the comparison.
        if is_aware and reference_date.tzinfo is None:
            reference_date = reference_date.replace(tzinfo=timezone.utc)
        elif not is_aware and reference_date.tzinfo is not None:
            reference_date = reference_date.astimezone(timezone.utc).replace(
                tzinfo=None
            )
        if col_type == pl.Date:
            return reference_date.date(), None

    return reference_date, None


@register(
    description="Count of values later than a reference date (default: now)",
    parameters={
        "reference_date": {
            "type": str,
            "required": False,
            "default": None,
            "description": (
                "ISO 8601 date or datetime to compare against. Defaults to the "
                "current time, which makes the metric irreproducible - pass "
                "this for an answer that does not change tomorrow. It was not "
                "registered at all before, so `quivra plugins list` showed no "
                "way to set it."
            ),
        }
    },
)
class FutureDateCheck:
    """Count of values strictly later than a reference date. ``max: 0``.

    Lower is better. **Nulls are skipped** - a comparison against null is null,
    which drops the row from the filter.

    **Not reproducible without `reference_date`.** The default is the current
    time, so the same data gives a different answer tomorrow. Pass an ISO 8601
    string or a Python `date`/`datetime` for a fixed answer; the reference is
    matched to the column's timezone awareness either way.

    A non-temporal column returns `None` with a warning rather than an error.
    It used to do neither consistently: a String column raised (failing the
    run) while an **Int64 column returned 0** - a plausible "no future dates"
    for a column holding no dates at all, which `scope: each_column` produces
    as a matter of course.
    """

    name = "future_date_check"

    def __call__(
        self,
        df: pl.LazyFrame,
        reference_date: str | datetime | date | None = None,
    ) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(
                value=None, error="No columns in slice - nothing to check."
            )

        col_name = col_names[0]
        col_type = schema[col_name]

        if not isinstance(col_type, TEMPORAL_DTYPES) and col_type not in (
            pl.Date,
            pl.Datetime,
        ):
            logger.warning(
                "Metric '%s' applied to non-temporal column '%s' (type: %s). "
                "Returning None.",
                self.name,
                col_name,
                col_type,
            )
            return MetricResult(
                value=None,
                details={
                    "reason": f"Column '{col_name}' is not a date or datetime "
                    f"({col_type})"
                },
            )

        ref_val, problem = _coerce_reference(reference_date, col_type)
        if problem is not None:
            return MetricResult(value=None, error=problem)

        try:
            invalid_count = (
                df.filter(pl.col(col_name) > ref_val).select(pl.len()).collect().item()
            )
            return MetricResult(
                value=invalid_count, details={"reference_date": str(ref_val)}
            )

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))
