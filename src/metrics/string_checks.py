import json

import polars as pl

from quivra.metric_result import MetricResult
from quivra.registry import register


@register
class EmailFormatCheck:
    """Calculates the percentage of values that match a valid email format.
    Ignores nulls.
    Returns a score between 0.0 and 1.0.
    """

    name = "email_format"

    # Simple regex for email validation
    # Note: Email regex can be very complex. This is a practical approximation.
    EMAIL_REGEX = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)

        col_name = col_names[0]

        # Count total non-nulls
        total_count = df.select(pl.col(col_name).drop_nulls().count()).collect().item()

        if total_count == 0:
            return MetricResult(value=1.0)  # No invalid emails found

        # Count matches
        match_count = (
            df.select(
                pl.col(col_name).drop_nulls().str.contains(self.EMAIL_REGEX).sum()
            )
            .collect()
            .item()
        )

        score = match_count / total_count
        return MetricResult(value=score)


@register
class UrlFormatCheck:
    """Calculates the percentage of values that match a valid URL format.
    Ignores nulls.
    Returns a score between 0.0 and 1.0.
    """

    name = "url_format"

    # Simple regex for URL validation
    URL_REGEX = r"^(http|https)://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(/.*)?$"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)

        col_name = col_names[0]

        total_count = df.select(pl.col(col_name).drop_nulls().count()).collect().item()

        if total_count == 0:
            return MetricResult(value=1.0)

        match_count = (
            df.select(pl.col(col_name).drop_nulls().str.contains(self.URL_REGEX).sum())
            .collect()
            .item()
        )

        score = match_count / total_count
        return MetricResult(value=score)

@register
class UuidFormatCheck:
    """Calculates the percentage of values that match a valid UUID v4 format.
    Ignores nulls.
    """

    name = "uuid_format"
    # UUID v4 regex
    UUID_REGEX = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-4[0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)
        col_name = col_names[0]

        total_count = df.select(pl.col(col_name).drop_nulls().count()).collect().item()
        if total_count == 0:
            return MetricResult(value=1.0)

        match_count = (
            df.select(pl.col(col_name).drop_nulls().str.contains(self.UUID_REGEX).sum())
            .collect()
            .item()
        )

        return MetricResult(value=match_count / total_count)


@register
class JsonParseableCheck:
    """Calculates the percentage of values that are valid JSON strings.
    Ignores nulls.
    """

    name = "json_parseable"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)
        col_name = col_names[0]

        def is_valid_json(x):
            if x is None:
                return True
            try:
                json.loads(x)
                return True
            except (ValueError, TypeError):
                return False

        # Filter nulls first
        df_clean = df.select(pl.col(col_name).drop_nulls())
        total_count = df_clean.select(pl.len()).collect().item()

        if total_count == 0:
            return MetricResult(value=1.0)

        # Use map_elements with return_dtype=pl.Boolean
        valid_count = (
            df_clean.select(
                pl.col(col_name)
                .map_elements(is_valid_json, return_dtype=pl.Boolean)
                .sum()
            )
            .collect()
            .item()
        )

        return MetricResult(value=valid_count / total_count)


@register
class PhoneFormatCheck:
    """Calculates the percentage of values that match a valid phone number format.
    Parameters:
        country: "US", "E164", or "Generic" (default: "Generic")
    """

    name = "phone_format"

    PATTERNS = {
        "US": r"^\+?1?[-. ]?\(?\d{3}\)?[-. ]?\d{3}[-. ]?\d{4}$",  # Loose US matching
        "E164": r"^\+[1-9]\d{1,14}$",
        "Generic": r"^\+?[\d\-\(\) ]{7,20}$",  # Very loose generic
    }

    def __init__(self, country: str = "Generic"):
        self.country = country
        self.regex = self.PATTERNS.get(country, self.PATTERNS["Generic"])

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)
        col_name = col_names[0]

        total_count = df.select(pl.col(col_name).drop_nulls().count()).collect().item()
        if total_count == 0:
            return MetricResult(value=1.0)

        match_count = (
            df.select(pl.col(col_name).drop_nulls().str.contains(self.regex).sum())
            .collect()
            .item()
        )

        return MetricResult(value=match_count / total_count)

@register
class EncodingCheck:
    """Calculates the percentage of values that do NOT contain the Unicode replacement character (U+FFFD).
    This indicates potential encoding issues during ingestion.
    Ignores nulls.
    """

    name = "encoding_check"
    REPLACEMENT_CHAR = "\ufffd"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)
        col_name = col_names[0]

        total_count = df.select(pl.col(col_name).drop_nulls().count()).collect().item()
        if total_count == 0:
            return MetricResult(value=1.0)

        # Count rows containing the replacement char
        bad_count = (
            df.select(
                pl.col(col_name)
                .drop_nulls()
                .str.contains(self.REPLACEMENT_CHAR, literal=True)
                .sum()
            )
            .collect()
            .item()
        )

        # Score is percentage of GOOD rows
        score = 1.0 - (bad_count / total_count)
        return MetricResult(value=score)
