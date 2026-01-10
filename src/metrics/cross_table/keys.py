import polars as pl

from quivra.metric_result import MetricResult
from quivra.registry import register


@register(
    description="Check if a composite key (multiple columns) is unique across the dataset",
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

    Returns the count of duplicate rows (Total - Unique).
    If ignore_nulls is True, rows with any null in the key columns are filtered out before checking uniqueness.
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
            "default": 1.0,
            "description": "Minimum uniqueness ratio (1.0 = fully unique, 0.0 = all duplicates)",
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
    threshold: float = 1.0,
) -> MetricResult:
    """Pre-join validation: Check if join keys are unique enough for safe joining.

    This metric helps identify potential join issues before execution:
    - For one-to-one joins: Both sides should have unique keys (ratio ≈ 1.0)
    - For many-to-one joins: Parent side should be unique
    - For many-to-many joins: Lower uniqueness expected

    Returns the uniqueness ratio (unique_count / total_count) for specified side(s).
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
        results = {}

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
            left_ratio = left_unique / left_total if left_total > 0 else 0.0

            results["left_uniqueness"] = {
                "ratio": round(left_ratio, 4),
                "unique_count": left_unique,
                "total_count": left_total,
                "duplicate_count": left_total - left_unique,
            }

        # Check right (parent) table uniqueness
        if side in ("right", "both"):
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
            right_ratio = right_unique / right_total if right_total > 0 else 0.0

            results["right_uniqueness"] = {
                "ratio": round(right_ratio, 4),
                "unique_count": right_unique,
                "total_count": right_total,
                "duplicate_count": right_total - right_unique,
            }

        # Calculate minimum ratio across checked sides
        ratios = []
        if "left_uniqueness" in results:
            ratios.append(results["left_uniqueness"]["ratio"])
        if "right_uniqueness" in results:
            ratios.append(results["right_uniqueness"]["ratio"])

        min_ratio = min(ratios) if ratios else 0.0
        results["passed_threshold"] = min_ratio >= threshold
        results["threshold"] = threshold

        return MetricResult(value=min_ratio, details=results)

    except Exception as e:
        return MetricResult(value=None, error=str(e))
