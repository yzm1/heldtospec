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
    """Check percentage of values that are valid UUIDs.
    Returns score 0.0 to 1.0.
    """

    name = "uuid_format"

    def __init__(self, version: int = 4):
        self.version = version

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)

        col_name = col_names[0]

        # UUID regex
        if self.version == 4:
            pattern = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-4[0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
        else:
            # Generic UUID
            pattern = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"

        total_count = df.select(pl.col(col_name).drop_nulls().count()).collect().item()

        if total_count == 0:
            return MetricResult(value=1.0)

        match_count = (
            df.select(pl.col(col_name).drop_nulls().str.contains(pattern).sum())
            .collect()
            .item()
        )

        return MetricResult(value=match_count / total_count)


@register
class JsonParseableCheck:
    """Check percentage of values that are valid JSON strings.
    Returns score 0.0 to 1.0.
    """

    name = "json_parseable"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)

        col_name = col_names[0]

        def is_valid_json(val):
            if val is None:
                return False
            try:
                json.loads(val)
                return True
            except (json.JSONDecodeError, TypeError):
                return False

        try:
            # Note: This is an expensive implementation using Python loop.
            # Polars doesn't have a cheap 'is_valid_json' expression yet.
            data = df.select(col_name).collect()
            values = data[col_name].to_list()
            non_null = [v for v in values if v is not None]

            if not non_null:
                return MetricResult(value=1.0)

            valid_count = sum(1 for v in non_null if is_valid_json(v))

            return MetricResult(value=valid_count / len(non_null))

        except Exception as e:
            return MetricResult(value=None, error=str(e))


@register
class PhoneFormatCheck:
    """Check if strings are valid phone numbers.
    Returns score 0.0 to 1.0.
    """

    name = "phone_format"

    def __init__(self, country: str = "Generic"):
        self.country = country

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)

        col_name = col_names[0]

        # Regex patterns
        if self.country.upper() == "US":
            pattern = r"^(\+1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}$"
        else:
            # Generic
            pattern = r"^\+?[\d\s.-]{7,20}$"

        try:
            stats = df.select(
                pl.col(col_name).drop_nulls().count().alias("total"),
                pl.col(col_name)
                .drop_nulls()
                .str.contains(pattern)
                .sum()
                .alias("valid_count"),
            ).collect()

            total = stats.item(0, "total")
            valid_count = stats.item(0, "valid_count")

            if total == 0:
                return MetricResult(value=1.0)

            return MetricResult(value=valid_count / total)

        except Exception as e:
            return MetricResult(value=None, error=str(e))


@register
class EncodingCheck:
    """Checks for the presence of the Unicode replacement character (\ufffd).
    This often indicates a decoding error when the data was originally loaded.
    Ignores nulls.
    Returns the percentage of strings that DO NOT contain the replacement character.
    Score 1.0 = Clean.
    """

    name = "encoding_check"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)

        col_name = col_names[0]

        total_count = df.select(pl.col(col_name).drop_nulls().count()).collect().item()

        if total_count == 0:
            return MetricResult(value=1.0)

        # Count BAD strings (containing \ufffd)
        bad_count = (
            df.select(pl.col(col_name).drop_nulls().str.contains("\ufffd").sum())
            .collect()
            .item()
        )

        score = 1.0 - (bad_count / total_count)
        return MetricResult(value=score)
