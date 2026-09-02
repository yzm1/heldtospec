import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register(
    description="Check if a composite key (multiple columns) is unique across the dataset",
    input_mode=MetricInputMode.SLICE,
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

    Returns the **count of duplicate rows** (total - unique). Lower is better,
    so the rule is ``max:``; `max: 0` demands a genuinely unique key. An empty
    table gives 0, which is true - it has no duplicates.

    Compare `join_key_uniqueness` in this module, which answers the same
    question from the other end, as a *ratio of unique rows* where higher is
    better and the rule is ``min:``.

    Nulls count as equal to each other unless `ignore_nulls` is set: two rows
    that are null across the whole key read as one duplicate, which is not
    SQL's rule for unique constraints. Set `ignore_nulls: true` to skip those
    rows instead.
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
    description="Check uniqueness of join key columns before joining - validates that keys suitable for joining are unique",
    input_mode=MetricInputMode.SLICE,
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
            "default": None,
            "description": (
                "Minimum uniqueness ratio (1.0 = fully unique, 0.0 = all "
                "duplicates). Supply it and falling short is reported as an "
                "error, which fails the run; leave it out and the metric only "
                "reports, with `details['passed_threshold']` measured against "
                "1.0. It used to compute that flag and discard the verdict, so "
                "a parameter named `threshold` never gated anything."
            ),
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
    threshold: float | None = None,
) -> MetricResult:
    """Pre-join validation: Check if join keys are unique enough for safe joining.

    This metric helps identify potential join issues before execution:
    - For one-to-one joins: Both sides should have unique keys (ratio ~ 1.0)
    - For many-to-one joins: Parent side should be unique
    - For many-to-many joins: Lower uniqueness expected

    Returns the **lowest** uniqueness ratio across the checked sides, from 0.0
    to 1.0. Higher is better, so the rule is ``min:``.

    `threshold` gates. It used to compute ``details['passed_threshold']`` and
    then return the ratio anyway with no error, so a parameter named
    `threshold` never failed anything::

        threshold=1.0, ratio 0.6667 -> passed_threshold False, error None, exit 0

    Supplying it now produces an error, which fails the run - the same shape
    `pearson_r`'s `min_abs_correlation` already uses. Leaving it out keeps the
    old reporting-only behaviour, and `passed_threshold` is still measured
    against 1.0 so nothing that reads that flag changes.

    Compare `composite_key_unique` in this module, which answers the same
    question from the other end: it returns a *count of duplicate rows* (lower
    is better, ``max:``) where this returns a *ratio of unique rows* (higher is
    better, ``min:``). They also disagreed about an empty table - 0 duplicates,
    which is true, against a ratio of 0.0, which claims every key is a
    duplicate. An empty side now yields `None`, since `0/0` has no answer; a
    threshold attached to it is reported as unevaluated rather than silently
    skipped.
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
        results: dict[str, object] = {}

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
            # `0/0` has no answer. Returning 0.0 asserted that every key was
            # a duplicate, which is false, and made an empty table fail a
            # `min:` rule for the wrong reason.
            left_ratio = left_unique / left_total if left_total > 0 else None

            results["left_uniqueness"] = {
                "ratio": round(left_ratio, 4) if left_ratio is not None else None,
                "unique_count": left_unique,
                "total_count": left_total,
                "duplicate_count": left_total - left_unique,
            }

        # Check right (parent) table uniqueness
        if side in ("right", "both"):
            assert references is not None and parent is not None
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
            right_ratio = right_unique / right_total if right_total > 0 else None

            results["right_uniqueness"] = {
                "ratio": round(right_ratio, 4) if right_ratio is not None else None,
                "unique_count": right_unique,
                "total_count": right_total,
                "duplicate_count": right_total - right_unique,
            }

        # Lowest ratio across the checked sides. `side` is validated above, so
        # at least one side is always present; a None means that side was empty.
        ratios: list[float | None] = []
        for key in ("left_uniqueness", "right_uniqueness"):
            side_result = results.get(key)
            if isinstance(side_result, dict):
                ratio = side_result.get("ratio")
                if ratio is None or isinstance(ratio, int | float):
                    ratios.append(float(ratio) if ratio is not None else None)
        if any(ratio is None for ratio in ratios):
            results["passed_threshold"] = None
            results["threshold"] = threshold
            return MetricResult(value=None, details=results)

        numeric_ratios = [ratio for ratio in ratios if ratio is not None]
        min_ratio = min(numeric_ratios)
        # `passed_threshold` is still measured against 1.0 when no threshold
        # was supplied, so anything reading that flag is unaffected.
        effective = 1.0 if threshold is None else threshold
        results["passed_threshold"] = min_ratio >= effective
        results["threshold"] = effective

        if threshold is not None and min_ratio < threshold:
            return MetricResult(
                value=min_ratio,
                error=(
                    f"Join key uniqueness {min_ratio} is below the required "
                    f"threshold of {threshold}."
                ),
                details=results,
            )

        return MetricResult(value=min_ratio, details=results)

    except Exception as e:
        return MetricResult(value=None, error=str(e))
