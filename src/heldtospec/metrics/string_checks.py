import json

import polars as pl

from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register

#: Every metric here matches a pattern against text. Four of the six used to
#: reach `str.contains` on whatever column they were handed and raise::
#:
#:     email_format   on an Int64 column -> MetricError: expected String type, got: i64
#:
#: which fails the whole run - and `scope: each_column` applies a metric to
#: every column of the dataset, so one numeric column was enough. A fifth,
#: `phone_format`, caught it and returned an error; `json_parseable` returned
#: **0.0**, claiming every value was invalid JSON. Three behaviours across six
#: siblings, one of them a wrong answer rather than a refusal.
#:
#: `basic_stats` settled this shape already (Finding 194): the wrong dtype is
#: None with a warning, not an exception and not a score.
STRING_DTYPES = (pl.String, pl.Utf8, pl.Categorical)


def _text_column(df: pl.LazyFrame, metric_name: str) -> str | MetricResult:
    """The single text column of a slice, or the result to return instead."""
    schema = df.collect_schema()
    names = schema.names()
    if not names:
        return MetricResult(value=None, error="No columns in slice - nothing to check.")
    column = names[0]
    dtype = schema[column]
    if dtype not in STRING_DTYPES and dtype != pl.Null:
        logger.warning(
            "Metric '%s' applied to non-string column '%s' (type: %s). Returning None.",
            metric_name,
            column,
            dtype,
        )
        # `value=None` and no `error`: an `error` fails the run, and at
        # `scope: each_column` a text metric meets a numeric column as a matter
        # of course. That is the shape `basic_stats` settled on for the mirror
        # case, and since Finding 200 a threshold attached to a None is
        # reported as unevaluated rather than silently skipped.
        return MetricResult(
            value=None,
            details={"reason": f"Column '{column}' is not a string type ({dtype})"},
        )
    return column


@register(description="Ratio (0-1) of values matching a valid email format")
class EmailFormatCheck:
    """Ratio (0-1) of values matching a practical email pattern.

    All six metrics in this module return a **ratio from 0.0 to 1.0** where
    higher is better, so the rule is ``min:`` - `min: 1.0` demands that every
    value matches. Their summary lines said "percentage" while the next line
    said "score between 0.0 and 1.0"; the registered description is what
    `heldtospec plugins list` prints, so `max: 5` meaning five percent would have
    meant five hundred.

    Nulls are ignored. A column with nothing left after dropping them scores
    1.0 - there are no invalid values - while a slice with no column at all is
    `None` with an error, since there is nothing to have an opinion about.
    A non-string column is also `None`, with a warning, rather than an
    exception.
    """

    name = "email_format"

    # Simple regex for email validation
    # Note: Email regex can be very complex. This is a practical approximation.
    EMAIL_REGEX = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        col_name = _text_column(df, self.name)
        if isinstance(col_name, MetricResult):
            return col_name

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


@register(description="Ratio (0-1) of values matching a valid URL format")
class UrlFormatCheck:
    """Ratio (0-1) of values matching an http(s) URL pattern.

    All six metrics in this module return a **ratio from 0.0 to 1.0** where
    higher is better, so the rule is ``min:`` - `min: 1.0` demands that every
    value matches. Their summary lines said "percentage" while the next line
    said "score between 0.0 and 1.0"; the registered description is what
    `heldtospec plugins list` prints, so `max: 5` meaning five percent would have
    meant five hundred.

    Nulls are ignored. A column with nothing left after dropping them scores
    1.0 - there are no invalid values - while a slice with no column at all is
    `None` with an error, since there is nothing to have an opinion about.
    A non-string column is also `None`, with a warning, rather than an
    exception.
    """

    name = "url_format"

    # Simple regex for URL validation
    URL_REGEX = r"^(http|https)://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(/.*)?$"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        col_name = _text_column(df, self.name)
        if isinstance(col_name, MetricResult):
            return col_name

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
    description="Ratio (0-1) of values that are valid UUIDs",
    parameters={
        "version": {
            "type": int,
            "required": False,
            "default": None,
            "description": (
                "UUID version to require. 4 (the default) demands a version-4 "
                "UUID; anything else accepts any UUID shape."
            ),
        },
    },
)
class UuidFormatCheck:
    """Ratio (0-1) of values that are valid UUIDs.

    `version` selects the pattern: 4 (the default) requires a version-4 UUID,
    anything else accepts any UUID shape. It was a constructor argument only,
    and the registry instantiates metric classes with no arguments, so no
    config could reach it - this metric always demanded v4.

    All six metrics in this module return a **ratio from 0.0 to 1.0** where
    higher is better, so the rule is ``min:`` - `min: 1.0` demands that every
    value matches. Their summary lines said "percentage" while the next line
    said "score between 0.0 and 1.0"; the registered description is what
    `heldtospec plugins list` prints, so `max: 5` meaning five percent would have
    meant five hundred.

    Nulls are ignored. A column with nothing left after dropping them scores
    1.0 - there are no invalid values - while a slice with no column at all is
    `None` with an error, since there is nothing to have an opinion about.
    A non-string column is also `None`, with a warning, rather than an
    exception.
    """

    name = "uuid_format"

    def __init__(self, version: int = 4):
        self.version = version

    def __call__(self, df: pl.LazyFrame, version: int | None = None) -> MetricResult:
        # `version` was a constructor argument only, and the registry
        # instantiates metric classes with no arguments, so no config could
        # reach it - `uuid_format` always demanded v4. Same shape as the
        # Z-score cutoff in Finding 221.
        if version is None:
            version = self.version

        col_name = _text_column(df, self.name)
        if isinstance(col_name, MetricResult):
            return col_name

        # UUID regex
        if version == 4:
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


@register(description="Ratio (0-1) of values that parse as JSON")
class JsonParseableCheck:
    """Ratio (0-1) of values that parse as JSON.

    Note this one is a Python loop over the collected column - Polars has no
    cheap JSON-validity expression - so it is the slowest metric here.

    All six metrics in this module return a **ratio from 0.0 to 1.0** where
    higher is better, so the rule is ``min:`` - `min: 1.0` demands that every
    value matches. Their summary lines said "percentage" while the next line
    said "score between 0.0 and 1.0"; the registered description is what
    `heldtospec plugins list` prints, so `max: 5` meaning five percent would have
    meant five hundred.

    Nulls are ignored. A column with nothing left after dropping them scores
    1.0 - there are no invalid values - while a slice with no column at all is
    `None` with an error, since there is nothing to have an opinion about.
    A non-string column is also `None`, with a warning, rather than an
    exception.
    """

    name = "json_parseable"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        col_name = _text_column(df, self.name)
        if isinstance(col_name, MetricResult):
            return col_name

        def is_valid_json(val: str | None) -> bool:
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


@register(
    description="Ratio (0-1) of values matching a phone-number pattern",
    parameters={
        "country": {
            "type": str,
            "required": False,
            "default": None,
            "description": (
                "'US' selects a US-specific pattern; anything else uses a "
                "generic one. Defaults to generic."
            ),
        },
    },
)
class PhoneFormatCheck:
    """Ratio (0-1) of values matching a phone-number pattern.

    `country="US"` selects a US-specific pattern; anything else uses a generic
    one. It was a constructor argument only, so no config could reach it and
    the US branch was unreachable in every shipped run.

    All six metrics in this module return a **ratio from 0.0 to 1.0** where
    higher is better, so the rule is ``min:`` - `min: 1.0` demands that every
    value matches. Their summary lines said "percentage" while the next line
    said "score between 0.0 and 1.0"; the registered description is what
    `heldtospec plugins list` prints, so `max: 5` meaning five percent would have
    meant five hundred.

    Nulls are ignored. A column with nothing left after dropping them scores
    1.0 - there are no invalid values - while a slice with no column at all is
    `None` with an error, since there is nothing to have an opinion about.
    A non-string column is also `None`, with a warning, rather than an
    exception.
    """

    name = "phone_format"

    def __init__(self, country: str = "Generic"):
        self.country = country

    def __call__(self, df: pl.LazyFrame, country: str | None = None) -> MetricResult:
        # Constructor-only, like `uuid_format`'s `version`: the US branch below
        # was unreachable from any config, so this metric always used the
        # generic pattern.
        if country is None:
            country = self.country

        col_name = _text_column(df, self.name)
        if isinstance(col_name, MetricResult):
            return col_name

        # Regex patterns
        if country.upper() == "US":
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


@register(
    description=(
        "Ratio (0-1) of values free of the Unicode replacement character U+FFFD"
    )
)
class EncodingCheck:
    """Ratio (0-1) of values free of the Unicode replacement character (U+FFFD).

    U+FFFD usually means the data was decoded with the wrong codec when it was
    loaded, so 1.0 is clean and lower means more damaged values.

    All six metrics in this module return a **ratio from 0.0 to 1.0** where
    higher is better, so the rule is ``min:`` - `min: 1.0` demands that every
    value matches. Their summary lines said "percentage" while the next line
    said "score between 0.0 and 1.0"; the registered description is what
    `heldtospec plugins list` prints, so `max: 5` meaning five percent would have
    meant five hundred.

    Nulls are ignored. A column with nothing left after dropping them scores
    1.0 - there are no invalid values - while a slice with no column at all is
    `None` with an error, since there is nothing to have an opinion about.
    A non-string column is also `None`, with a warning, rather than an
    exception.
    """

    name = "encoding_check"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        col_name = _text_column(df, self.name)
        if isinstance(col_name, MetricResult):
            return col_name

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
