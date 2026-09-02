import polars as pl
import pytest

from heldtospec.metrics.string_checks import (
    EmailFormatCheck,
    EncodingCheck,
    JsonParseableCheck,
    PhoneFormatCheck,
    UrlFormatCheck,
    UuidFormatCheck,
)


def test_email_format_check():
    metric = EmailFormatCheck()

    # Case 1: All valid
    df1 = pl.LazyFrame({"email": ["test@example.com", "user.name@domain.co.uk"]})
    assert metric(df1).value == 1.0

    # Case 2: None valid
    df2 = pl.LazyFrame({"email": ["invalid", "test@"]})
    assert metric(df2).value == 0.0

    # Case 3: Mixed
    df3 = pl.LazyFrame({"email": ["valid@example.com", "invalid"]})
    assert metric(df3).value == 0.5

    # Case 4: With nulls
    df4 = pl.LazyFrame({"email": ["valid@example.com", None]})
    assert metric(df4).value == 1.0

    # Case 5: Empty
    df5 = pl.LazyFrame({"email": []}, schema={"email": pl.String})
    assert metric(df5).value == 1.0


def test_url_format_check():
    metric = UrlFormatCheck()

    # Case 1: Valid URLs
    df1 = pl.LazyFrame({"url": ["http://example.com", "https://sub.domain.org/path"]})
    assert metric(df1).value == 1.0

    # Case 2: Invalid URLs
    df2 = pl.LazyFrame({"url": ["ftp://example.com", "example.com", "http:/broken"]})
    assert metric(df2).value == 0.0

    # Case 3: Mixed
    df3 = pl.LazyFrame({"url": ["https://valid.com", "invalid"]})
    assert metric(df3).value == 0.5


def test_uuid_format_check():
    metric = UuidFormatCheck()

    valid_uuid = "123e4567-e89b-42d3-a456-426614174000"  # v4
    # invalid_uuid = "123e4567-e89b-12d3-a456-426614174000" # v1 (not v4 per regex?)

    df1 = pl.LazyFrame({"uuid": [valid_uuid]})
    assert metric(df1).value == 1.0

    df2 = pl.LazyFrame({"uuid": ["invalid-uuid", "12345"]})
    assert metric(df2).value == 0.0


def test_json_parseable_check():
    metric = JsonParseableCheck()

    df1 = pl.LazyFrame({"json": ['{"a": 1}', "[1, 2, 3]"]})
    assert metric(df1).value == 1.0

    df2 = pl.LazyFrame({"json": ["{invalid}", "not json"]})
    assert metric(df2).value == 0.0

    df3 = pl.LazyFrame({"json": ['{"a": 1}', "invalid"]})
    assert metric(df3).value == 0.5


def test_phone_format_check():
    # Generic
    metric_gen = PhoneFormatCheck()
    df1 = pl.LazyFrame({"phone": ["+1-555-555-5555", "5555555555"]})
    assert metric_gen(df1).value == 1.0

    # US
    metric_us = PhoneFormatCheck(country="US")
    df2 = pl.LazyFrame({"phone": ["(555) 555-5555", "555-555-5555", "+15555555555"]})
    assert metric_us(df2).value == 1.0

    df3 = pl.LazyFrame({"phone": ["123", "invalid"]})
    assert metric_us(df3).value == 0.0


def test_encoding_check():
    metric = EncodingCheck()

    # Case 1: Valid UTF-8
    df1 = pl.LazyFrame({"text": ["hello", "world", "café"]})
    assert metric(df1).value == 1.0

    # Case 2: With replacement char
    # \ufffd is the replacement char
    df2 = pl.LazyFrame({"text": ["hello", "bad\ufffdencoding"]})
    assert metric(df2).value == 0.5

    # Case 3: All bad
    df3 = pl.LazyFrame({"text": ["\ufffd", "\ufffd\ufffd"]})
    assert metric(df3).value == 0.0


NAMES = [
    "email_format",
    "url_format",
    "uuid_format",
    "json_parseable",
    "phone_format",
    "encoding_check",
]


def _metric(name):
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import get_all_metrics

    discover_and_load_all_metrics()
    return get_all_metrics()[name]


class TestANonStringColumnIsRefusedNotFatal:
    """Four of the six reached `str.contains` on whatever they were handed::

        email_format on an Int64 column
          -> MetricError: expected String type, got: i64

    which fails the whole run - and `scope: each_column` applies a metric to
    every column, so one numeric column was enough. `phone_format` caught it
    and returned an error; `json_parseable` returned **0.0**, claiming every
    value was invalid JSON. Three behaviours across six siblings, one of them a
    wrong answer rather than a refusal.
    """

    NUMERIC = pl.LazyFrame({"v": [1, 2, 3]})

    @pytest.mark.parametrize("name", NAMES)
    def test_it_returns_none_rather_than_raising(self, name):
        result = _metric(name)(self.NUMERIC)
        assert result.value is None

    @pytest.mark.parametrize("name", NAMES)
    def test_it_does_not_carry_an_error_that_would_fail_the_run(self, name):
        """An `error` fails the run, and meeting a numeric column under
        `scope: each_column` is ordinary."""
        assert _metric(name)(self.NUMERIC).error is None

    @pytest.mark.parametrize("name", NAMES)
    def test_the_reason_names_the_column_and_the_dtype(self, name):
        details = _metric(name)(self.NUMERIC).details
        assert "'v'" in details["reason"]
        assert "Int64" in details["reason"]

    def test_json_parseable_no_longer_claims_everything_is_invalid(self):
        """It used to return 0.0 - a wrong answer, not a refusal."""
        assert _metric("json_parseable")(self.NUMERIC).value is None

    @pytest.mark.parametrize("name", NAMES)
    def test_a_real_string_column_is_unaffected(self, name):
        """The case that must not move."""
        assert _metric(name)(pl.LazyFrame({"v": ["x"]})).value is not None


class TestNothingToCheckIsAnsweredConsistently:
    @pytest.mark.parametrize("name", NAMES)
    def test_an_all_null_column_scores_one(self, name):
        """No invalid values, which is true."""
        frame = pl.LazyFrame({"v": [None, None]}, schema={"v": pl.String})
        assert _metric(name)(frame).value == 1.0

    @pytest.mark.parametrize("name", NAMES)
    def test_a_slice_with_no_column_is_none_not_zero(self, name):
        """It scored 0.0 - the worst possible - for having nothing to check,
        while an all-null column scored 1.0 for the same situation."""
        result = _metric(name)(pl.LazyFrame())
        assert result.value is None
        assert "nothing to check" in result.error

    @pytest.mark.parametrize("name", NAMES)
    def test_every_metric_agrees_on_both_answers(self, name):
        """The property: the six must not disagree about the same input."""
        empty = _metric(name)(pl.LazyFrame()).value
        nulls = _metric(name)(
            pl.LazyFrame({"v": [None]}, schema={"v": pl.String})
        ).value
        assert (empty, nulls) == (None, 1.0)


class TestTheConstructorKnobsAreReachableFromAConfig:
    """`version` and `country` were constructor arguments, and the registry
    instantiates metric classes with no arguments - so no config could set
    them. `phone_format` always used the generic pattern and its US branch was
    unreachable; `uuid_format` always demanded v4."""

    V1_UUID = "c73bcdcc-2669-1de2-9e1a-9c9d29e6a4c1"
    US_PHONE = "(555) 555-5555"

    def test_both_parameters_are_registered(self):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        assert "version" in (get_metric_metadata("uuid_format").parameters or {})
        assert "country" in (get_metric_metadata("phone_format").parameters or {})

    def test_the_us_phone_pattern_can_be_selected(self):
        frame = pl.LazyFrame({"v": [self.US_PHONE]})
        assert _metric("phone_format")(frame, country="US").value == 1.0

    def test_the_generic_pattern_rejects_it(self):
        """Proves the parameter changed the behaviour rather than doing
        nothing."""
        frame = pl.LazyFrame({"v": [self.US_PHONE]})
        assert _metric("phone_format")(frame).value == 0.0

    def test_a_non_v4_uuid_can_be_accepted(self):
        frame = pl.LazyFrame({"v": [self.V1_UUID]})
        assert _metric("uuid_format")(frame, version=1).value == 1.0

    def test_the_default_still_demands_v4(self):
        frame = pl.LazyFrame({"v": [self.V1_UUID]})
        assert _metric("uuid_format")(frame).value == 0.0

    def test_the_constructor_form_still_works(self):
        """An existing test builds `PhoneFormatCheck(country="US")` directly."""
        from heldtospec.metrics.string_checks import PhoneFormatCheck

        frame = pl.LazyFrame({"v": [self.US_PHONE]})
        assert PhoneFormatCheck(country="US")(frame).value == 1.0


class TestTheDescriptionsSayRatioNotPercentage:
    """Each summary line said "percentage" and the next line said "score
    between 0.0 and 1.0". The registered description is what `heldtospec plugins
    list` prints, so `max: 5` meaning five percent meant five hundred."""

    @pytest.mark.parametrize("name", NAMES)
    def test_no_description_calls_a_ratio_a_percentage(self, name):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        description = get_metric_metadata(name).description.lower()
        assert "percentage" not in description, description

    @pytest.mark.parametrize("name", NAMES)
    def test_the_value_really_is_between_zero_and_one(self, name):
        frame = pl.LazyFrame({"v": ["a@b.com", "nonsense", "{}", "+1-555-555-5555"]})
        value = _metric(name)(frame).value
        assert 0.0 <= value <= 1.0
