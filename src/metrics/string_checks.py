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


@register(
    description="Check percentage of values that are valid UUIDs",
    parameters={
        "version": {
            "type": int,
            "required": False,
            "default": 4,
            "description": "UUID version to check (currently only 4 is strictly checked by regex, others use generic)",
        }
    },
)
def uuid_format(df: pl.LazyFrame, version: int = 4) -> MetricResult:
    """Check percentage of values that are valid UUIDs.

    Args:
        df: LazyFrame with one string column.
        version: UUID version (default 4).

    Returns:
        Percentage of valid UUIDs (0-100).
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=100.0)

    col_name = col_names[0]

    # UUID regex
    # v4: xxxxxxxx-xxxx-4xxx-[89ab]xxx-xxxxxxxxxxxx
    # Generic: xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx

    if version == 4:
        pattern = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-4[0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
    else:
        # Generic UUID
        pattern = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"

    total_count = df.select(pl.col(col_name).drop_nulls().count()).collect().item()

    if total_count == 0:
        return MetricResult(value=100.0)

    match_count = (
        df.select(pl.col(col_name).drop_nulls().str.contains(pattern).sum())
        .collect()
        .item()
    )

    return MetricResult(value=(match_count / total_count) * 100.0)


@register(description="Check percentage of values that are valid JSON strings")
def json_parseable(df: pl.LazyFrame) -> MetricResult:
    """Check percentage of values that are valid JSON strings.

    Args:
        df: LazyFrame with one string column.

    Returns:
        Percentage of valid JSON strings (0-100).
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=100.0)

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
        data = df.select(col_name).collect()
        values = data[col_name].to_list()
        non_null = [v for v in values if v is not None]

        if not non_null:
            return MetricResult(value=100.0)

        valid_count = sum(1 for v in non_null if is_valid_json(v))

        return MetricResult(value=(valid_count / len(non_null)) * 100.0)

    except Exception as e:
        return MetricResult(value=None, error=str(e))

@register(
    description="Check for valid UTF-8 encoding (absence of replacement characters)",
    parameters={},
)
def encoding_check(df: pl.LazyFrame) -> MetricResult:
    """Check for valid UTF-8 encoding (absence of replacement characters).

    Returns:
        Percentage of rows that do NOT contain the Unicode replacement character (\uFFFD).
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=100.0)

    col_name = col_names[0]
    if schema[col_name] != pl.String:
        return MetricResult(value=None, error=f"Column {col_name} is not String")

    try:
        # Count rows with replacement char
        # \uFFFD is the replacement char
        
        # We want % of valid rows.
        # Valid = NOT contains \uFFFD
        
        stats = df.select(
            pl.col(col_name).is_not_null().sum().alias("non_null"),
            pl.col(col_name).str.contains("\uFFFD", literal=True).sum().alias("invalid_count")
        ).collect()
        
        non_null = stats.item(0, "non_null")
        invalid_count = stats.item(0, "invalid_count")
        
        if non_null == 0:
            return MetricResult(value=100.0)
            
        valid_count = non_null - invalid_count
        return MetricResult(value=(valid_count / non_null) * 100.0)

    except Exception as e:
        return MetricResult(value=None, error=str(e))

@register(
    description="Check if strings are valid phone numbers",
    parameters={
        "country": {
            "type": str,
            "required": False,
            "default": "Generic",
            "description": "Country code for validation (e.g., 'US', 'Generic').",
        },
    },
)
def phone_format(df: pl.LazyFrame, country: str = "Generic") -> MetricResult:
    """Check if strings are valid phone numbers.

    Args:
        df: LazyFrame with one string column.
        country: 'US' or 'Generic'.

    Returns:
        Percentage of valid phone numbers.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=100.0)

    col_name = col_names[0]
    
    # Regex patterns
    # US: Optional +1, then 3 digits (area code), 3 digits, 4 digits. Separators allowed: - . space
    # Simplified US regex: ^(\+1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}$
    # Generic: E.164-ish. Optional +, then 7-15 digits.
    
    if country.upper() == "US":
        pattern = r"^(\+1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}$"
    else:
        # Generic: Allow + at start, then digits, spaces, dashes, dots.
        # Must have at least 7 digits.
        # This is hard to do purely with regex without stripping.
        # Let's use a simpler regex for Generic: ^\+?[\d\s.-]{7,20}$
        pattern = r"^\+?[\d\s.-]{7,20}$"

    try:
        stats = df.select(
            pl.col(col_name).is_not_null().sum().alias("total"),
            pl.col(col_name).str.contains(pattern).sum().alias("valid_count")
        ).collect()
        
        total = stats.item(0, "total")
        valid_count = stats.item(0, "valid_count")
        
        if total == 0:
            return MetricResult(value=100.0)
            
        return MetricResult(value=(valid_count / total) * 100.0)

    except Exception as e:
        return MetricResult(value=None, error=str(e))
