import polars as pl

PATTERNS = {
    "email": r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$",
    "url": r"^https?://(?:[-\w.]|(?:%[\da-fA-F]{2}))+",
    "uuid": r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    "ipv4": r"^(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$",
    "phone_us": r"^\+?1?\d{10}$|^\+?1?[\s.-]?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}$",
}


def detect_patterns(series: pl.Series) -> dict[str, int]:
    results: dict[str, int] = {}
    # Only check if series is string
    if series.dtype != pl.String:
        return results

    # Sample or full scan? Full scan is better for profile but slower.
    # Let's do full scan but maybe limit if too large?
    # For now, full scan.

    for name, pattern in PATTERNS.items():
        # count matches
        count = series.str.contains(pattern).sum()
        if count is not None and count > 0:
            results[name] = int(count)

    return results
