import polars as pl

from .strategy import InferenceStrategy


def analyze_completeness(series: pl.Series) -> tuple[float, bool]:
    """
    Analyzes nullity of a series.
    Returns:
        null_percentage: float (0.0 - 1.0)
        nullable: bool (True if nulls are present OR strategy allows it)
    """
    null_count = series.null_count()
    total_count = len(series)

    if total_count == 0:
        return 0.0, True

    null_percentage = null_count / total_count
    nullable = null_count > 0

    return null_percentage, nullable


def infer_completeness_rule(
    null_percentage: float, strategy: InferenceStrategy
) -> bool:
    """Decides if a column should be strictly non-nullable in the contract."""
    if strategy == InferenceStrategy.STRICT:
        return null_percentage == 0
    elif strategy == InferenceStrategy.RELAXED:
        return False  # Always allow nulls in relaxed mode? Or maybe only if percentage is significant?
        # Let's say relaxed means we don't enforce not-null unless we are very sure.
        # Actually, "nullable" in ColumnProfile usually means "can it be null?".
        # If we see nulls, it MUST be nullable.
        # If we don't see nulls...
        # STRICT: nullable=False
        # RELAXED: nullable=True (padding for unseen)

    return null_percentage == 0
