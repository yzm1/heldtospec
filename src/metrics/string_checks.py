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
