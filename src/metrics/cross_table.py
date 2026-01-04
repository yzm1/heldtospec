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

        # We need to count duplicates.
        # Polars doesn't have a direct "count duplicates" on LazyFrame without collecting or grouping.
        # Efficient way: count() - unique().count()

        # We can do this in one go with stats if we want, or just collect the counts.
        # Since we need exact counts, and unique() is expensive anyway, let's try to do it lazily.

        # Plan:
        # 1. Count total rows.
        # 2. Count unique rows.
        # 3. Diff.

        # Note: unique() on LazyFrame returns a LazyFrame.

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
