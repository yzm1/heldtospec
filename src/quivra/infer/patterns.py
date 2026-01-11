"""Pattern detection logic for schema inference."""

from typing import Optional

import polars as pl


def detect_common_pattern(series: pl.Series) -> str | None:
    """
    Detects if a string series matches a common regex pattern (UUID, Email, Date, etc.).
    Returns the regex string if >99.9% of non-null values match.
    """
    if series.dtype != pl.String:
        return None

    # Filter nulls
    non_nulls = series.drop_nulls()
    if len(non_nulls) == 0:
        return None

    row_count = len(non_nulls)
    threshold = 0.999  # Allow very small noise (0.1%)

    # Patterns to check (ordered by specificity)
    patterns = [
        # UUID (Exact)
        (
            r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
            "UUID",
        ),
        # ISO Date (YYYY-MM-DD)
        (r"^\d{4}-\d{2}-\d{2}$", "ISO Date"),
        # ISO Timestamp (Simple check)
        (
            r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$",
            "ISO Timestamp",
        ),
        # Email (Simple check)
        (r"^[\w\.-]+@[\w\.-]+\.\w+$", "Email"),
        # Integer stored as string
        (r"^-?\d+$", "Integer String"),
        # Alphanumeric
        (r"^[a-zA-Z0-9]+$", "Alphanumeric"),
    ]

    for regex, _ in patterns:
        try:
            # Use Polars engine to check pattern match
            match_count = non_nulls.str.contains(regex, strict=False).sum()

            if match_count / row_count >= threshold:
                return regex
        except Exception:
            continue

    return None
