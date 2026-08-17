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


# `infer_completeness_rule` used to live here: zero call sites anywhere in
# src/, and its body returned early with an unreachable block of commentary
# below the return, reasoning about a decision `engine.py` already makes
# inline. Removed rather than left as a second, divergent answer to the same
# question.
