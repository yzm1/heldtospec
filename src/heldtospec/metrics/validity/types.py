import polars as pl

from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register(
    description="Check percentage of values with type mismatch (e.g., numeric strings)"
)
def type_mismatch_check(df_slice: pl.LazyFrame) -> MetricResult:
    """Percentage of a String column's non-null values that look numeric.

    **HIGHER IS WORSE - threshold this with ``max:``, not ``min:``.** Almost
    every other proportion in this package (``regex_match``, ``email_format``,
    ``uuid_format``, ``date_format_consistency``) reports the share that is
    *valid*, so the top of the scale is the good end; this one reports the
    share that is *suspicious*, so the top is the bad end.

    The top of the scale is not the same number for all of them, which this
    note used to get wrong by naming 100.0 for the lot. ``regex_match``,
    ``date_format_consistency`` and this metric run 0-100; ``email_format``,
    ``uuid_format``, ``url_format``, ``phone_format``, ``json_parseable`` and
    ``encoding_check`` run 0-1 and never reach 100.0 at all. See the scale
    table in ``docs/METRICS.md``.

    Nothing in the value itself says either which direction or which scale, so
    a rule copied from a neighbouring metric silently inverts::

        checks:
          - type_mismatch_check:
              max: 5      # correct - at most 5% of values may look numeric

    "Looks numeric" means Python's ``float()`` accepts the stripped value.
    That is deliberately broad and worth knowing before setting a threshold -
    it counts ``inf``, ``-inf``, ``nan``, ``NaN``, ``Infinity``, ``1e5``,
    ``1_000`` (the underscore separator), ``+5``, ``-.5`` and non-ASCII digits
    such as ``٣`` and ``１２``; it does not count ``0x10`` or ``1,000``.
    (A Polars ``cast(Float64, strict=False)`` is 12x faster but disagrees on
    ``1_000`` and on both non-ASCII forms, so the row-wise loop is
    load-bearing, not an oversight - swapping it in would change the value.)

    Denominators and null semantics:

    * Nulls are excluded from both numerator and denominator - a null is not a
      value stored in the wrong type.
    * A column with **no non-null values** (all-null, or zero rows) has an
      empty denominator, so the percentage is undefined: ``None`` with an
      error, not ``0.0``. It used to return ``0.0``, which reads as "no
      mismatches" and passes any ``max:`` rule - a gate that cannot fail on
      the one input where nothing is known. The sibling ``regex_match``
      already answers this input the same way.

    Dtypes, which matter because ``scope: each_column`` broadcasts this metric
    across every column of the dataset:

    * **String** - measured, as above.
    * **Numeric** - ``0.0``. This is true by construction rather than
      measured: a column Polars has already typed as Int64/Float64 cannot
      hold a numeric-looking string. Kept as it shipped; see IC-71 for
      whether "not applicable" is better served by ``None``.
    * **Anything else** (Boolean, Date, Datetime, List, Categorical, ...) -
      ``None`` with a warning and *no* error, so an inapplicable column
      neither answers nor fails the run.

    Args:
        df_slice: LazyFrame whose first column is the one checked.

    Returns:
        MetricResult whose value is the percentage of non-null values that
        look numeric (0-100), or None where the question does not apply.
    """
    schema = df_slice.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns in slice - nothing to check.")

    col_name = col_names[0]
    col_type = schema[col_name]

    # String columns: check for numeric-looking strings
    if col_type == pl.String:
        data = df_slice.select(col_name).collect()
        values = data[col_name].to_list()
        non_null = [v for v in values if v is not None]

        if not non_null:
            return MetricResult(
                value=None,
                error="No non-null values to check for type mismatch.",
            )

        numeric_looking = 0
        for v in non_null:
            try:
                float(str(v).strip())
                numeric_looking += 1
            except (ValueError, AttributeError):
                pass

        return MetricResult(
            value=(numeric_looking / len(non_null)) * 100.0,
            details={
                "numeric_looking": numeric_looking,
                "checked": len(non_null),
                "nulls_excluded": len(values) - len(non_null),
                "dtype": str(col_type),
            },
        )

    # Numeric columns: a numeric-looking string cannot be stored in one.
    elif col_type.is_numeric():
        return MetricResult(
            value=0.0,
            details={
                "dtype": str(col_type),
                "reason": "numeric dtype cannot hold a numeric-looking string",
            },
        )

    # Other types: not applicable - say nothing rather than answer 0.
    else:
        logger.warning(
            "Metric 'type_mismatch_check' applied to column '%s' of type %s; "
            "only String and numeric columns are meaningful. Returning None.",
            col_name,
            col_type,
        )
        return MetricResult(
            value=None,
            details={
                "reason": f"Column '{col_name}' is neither String nor numeric "
                f"({col_type})"
            },
        )
