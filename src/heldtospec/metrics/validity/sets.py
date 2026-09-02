from typing import Any

import polars as pl

from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register(
    description="Check percentage of values in an allowed set",
    parameters={
        "allowed": {
            "type": list,
            "required": True,
            "description": "Allowed values (list)",
        }
    },
)
def enum_check(df_slice: pl.LazyFrame, allowed: list) -> MetricResult:
    """Percentage of non-null values contained in `allowed`. ``min:``.

    Membership is tested by **value first, then by text**. It used to be text
    only - ``str(v) in {str(a) for a in allowed}`` - which is forgiving in one
    direction and wrong in the other::

        column [1, 2, 3]    allowed ['1', '2']   ->  66.67   (int matched str)
        column [1.0, 2.0]   allowed [1, 2]       ->   0.0    (str(1.0) != '1')

    The second is simply wrong: both values *are* in the allowed set, and the
    metric reported none of them were. Comparing the raw values first fixes it
    while keeping the text fallback that made the first line work.

    Note `allowed_values` uses Polars' `is_in`, which is type-strict and
    *errors* on the first line rather than matching it - see the table.

    Three metrics here answer "is this value in the set", and they do not agree
    on unit or direction. Measured on `["A", "B", "C", "D", "A"]`:

    ==================  ======  ==============================  ======
    metric              value   counts                          rule
    ==================  ======  ==============================  ======
    enum_check            60.0  % of non-null IN `allowed`      min:
    allowed_values           2  rows NOT in `values`            max:
    forbidden_values         2  rows that ARE in `values`       max:
    ==================  ======  ==============================  ======

    `enum_check` and `allowed_values` are the same check from opposite ends,
    and they spell their parameter differently - ``allowed`` against
    ``values``. That is the same pair-shape as `range_check`/`value_range` in
    `ranges.py` (IC-65); the values are left alone and the contract written
    down, for the same reason.

    **Nulls are skipped by all three.** `enum_check` drops them from its
    denominator; `is_in` returns null for a null, and a null predicate drops
    the row from the filter.
    """

    schema = df_slice.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns in slice - nothing to check.")

    col_name = col_names[0]
    data = df_slice.select(col_name).collect()
    values = data[col_name].to_list()

    non_null_values = [v for v in values if v is not None]
    if not non_null_values:
        # A percentage over an empty denominator is undefined; 100.0 claimed
        # every value was allowed about a column with no values. See Finding
        # 247 - a *count* metric may honestly return 0 here, and
        # `allowed_values` below does.
        return MetricResult(
            value=None,
            error="No non-null values to check against the allowed set.",
            details={"matched": 0, "checked": 0},
        )

    # Raw values first, text second. `1.0 in {1, 2}` is True in Python, so the
    # int/float boundary that broke the text-only comparison is handled; the
    # text set keeps `1` matching `'1'`, which is what the old behaviour did.
    try:
        allowed_raw = set(allowed)
    except TypeError:  # unhashable entries, e.g. a list in the config
        allowed_raw = set()
    allowed_text = {str(v) for v in allowed}

    matches = sum(
        1 for v in non_null_values if v in allowed_raw or str(v) in allowed_text
    )

    return MetricResult(
        value=(matches / len(non_null_values)) * 100.0,
        details={"matched": matches, "checked": len(non_null_values)},
    )


@register(
    description="Count of rows whose value is NOT in the allowed list",
    parameters={
        "values": {
            "type": list,
            "required": True,
            "description": (
                "The allowed values. Matched with Polars' `is_in`, which is "
                "type-strict: a list of strings against an integer column is "
                "an error, not a mismatch."
            ),
        }
    },
)
class AllowedValues:
    """Count of rows whose value is NOT in `values`. ``max: 0``.

    Lower is better. Matching uses Polars' `is_in`, which is **type-strict** -
    `values=['1','2']` against an Int64 column raises rather than matching,
    where `enum_check` would stringify and match. Neither metric registered
    this parameter at all before, so `heldtospec plugins list` showed no argument
    for a metric that requires one.

    An empty `values` list means "nothing is allowed", so every non-null row
    counts. That is a strange thing to write but an honest answer to it, and it
    is left alone; contrast `value_range`, where *no bound at all* was supplied
    and returning 0 was a pass with no criterion (Finding 246).

    Three metrics here answer "is this value in the set", and they do not agree
    on unit or direction. Measured on `["A", "B", "C", "D", "A"]`:

    ==================  ======  ==============================  ======
    metric              value   counts                          rule
    ==================  ======  ==============================  ======
    enum_check            60.0  % of non-null IN `allowed`      min:
    allowed_values           2  rows NOT in `values`            max:
    forbidden_values         2  rows that ARE in `values`       max:
    ==================  ======  ==============================  ======

    `enum_check` and `allowed_values` are the same check from opposite ends,
    and they spell their parameter differently - ``allowed`` against
    ``values``. That is the same pair-shape as `range_check`/`value_range` in
    `ranges.py` (IC-65); the values are left alone and the contract written
    down, for the same reason.

    **Nulls are skipped by all three.** `enum_check` drops them from its
    denominator; `is_in` returns null for a null, and a null predicate drops
    the row from the filter.
    """

    name = "allowed_values"

    def __call__(self, df: pl.LazyFrame, values: list[Any]) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        try:
            # Filter for values NOT in the allowed list
            # is_in returns boolean, ~ negates it
            invalid_count = (
                df.filter(~pl.col(col_name).is_in(values))
                .select(pl.len())
                .collect()
                .item()
            )
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


@register(
    description="Count of rows whose value IS in the forbidden list",
    parameters={
        "values": {
            "type": list,
            "required": True,
            "description": (
                "The forbidden values. Matched with Polars' `is_in`, which is "
                "type-strict."
            ),
        }
    },
)
class ForbiddenValues:
    """Count of rows whose value IS in `values`. ``max: 0``.

    Lower is better. An empty `values` list means "nothing is forbidden" and
    honestly returns 0.

    Three metrics here answer "is this value in the set", and they do not agree
    on unit or direction. Measured on `["A", "B", "C", "D", "A"]`:

    ==================  ======  ==============================  ======
    metric              value   counts                          rule
    ==================  ======  ==============================  ======
    enum_check            60.0  % of non-null IN `allowed`      min:
    allowed_values           2  rows NOT in `values`            max:
    forbidden_values         2  rows that ARE in `values`       max:
    ==================  ======  ==============================  ======

    `enum_check` and `allowed_values` are the same check from opposite ends,
    and they spell their parameter differently - ``allowed`` against
    ``values``. That is the same pair-shape as `range_check`/`value_range` in
    `ranges.py` (IC-65); the values are left alone and the contract written
    down, for the same reason.

    **Nulls are skipped by all three.** `enum_check` drops them from its
    denominator; `is_in` returns null for a null, and a null predicate drops
    the row from the filter.
    """

    name = "forbidden_values"

    def __call__(self, df: pl.LazyFrame, values: list[Any]) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        try:
            # Filter for values IN the forbidden list
            invalid_count = (
                df.filter(pl.col(col_name).is_in(values))
                .select(pl.len())
                .collect()
                .item()
            )
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))
