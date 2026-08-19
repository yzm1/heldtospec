from datetime import datetime, timedelta

import polars as pl
import pytest

from quivra.metric_result import MetricResult
from quivra.metrics.validity_checks import (
    AllowedValues,
    ForbiddenValues,
    FutureDateCheck,
    LeadingTrailingWhitespace,
    StringLengthRange,
    ValueRange,
    monotonic_check,
)


def test_value_range():
    df = pl.LazyFrame({"a": [1, 5, 10, 15, 20]})
    metric = ValueRange()

    # Test min only
    result = metric(df, min_value=5)
    assert result.value == 1  # 1 is < 5

    # Test max only
    result = metric(df, max_value=15)
    assert result.value == 1  # 20 is > 15

    # Test range
    result = metric(df, min_value=5, max_value=15)
    assert result.value == 2  # 1 and 20 are out of range

    # Test no range
    result = metric(df)
    assert result.value == 0


def test_allowed_values():
    df = pl.LazyFrame({"a": ["A", "B", "C", "D"]})
    metric = AllowedValues()

    result = metric(df, values=["A", "B"])
    assert result.value == 2  # C and D are invalid


def test_forbidden_values():
    df = pl.LazyFrame({"a": ["A", "B", "C", "D"]})
    metric = ForbiddenValues()

    result = metric(df, values=["A", "B"])
    assert result.value == 2  # A and B are invalid


def test_string_length_range():
    df = pl.LazyFrame({"a": ["a", "bb", "ccc", "dddd", "eeeee"]})
    metric = StringLengthRange()

    # Test min
    result = metric(df, min_length=3)
    assert result.value == 2  # "a", "bb"

    # Test max
    result = metric(df, max_length=3)
    assert result.value == 2  # "dddd", "eeeee"

    # Test range
    result = metric(df, min_length=2, max_length=4)
    assert result.value == 2  # "a" (1), "eeeee" (5)


def test_leading_trailing_whitespace():
    df = pl.LazyFrame({"a": ["clean", " leading", "trailing ", " both ", "  double  "]})
    metric = LeadingTrailingWhitespace()

    result = metric(df)
    assert result.value == 4  # All except "clean"


def test_future_date_check():
    now = datetime.now()
    future = now + timedelta(days=1)
    past = now - timedelta(days=1)

    df = pl.LazyFrame({"d": [now, future, past]})
    metric = FutureDateCheck()

    # Test with default (now)
    # future is > now (invalid)
    # now is not > now (valid)
    # past is < now (valid)
    # So 1 invalid
    result = metric(df)
    assert result.value == 1

    # Test with explicit reference date
    # Set ref to future + 1 day
    ref = future + timedelta(days=1)
    result = metric(df, reference_date=ref)
    assert result.value == 0  # All are before ref

    # Set ref to past
    result = metric(df, reference_date=past)
    assert result.value == 2  # now and future are > past


def test_monotonic_check_increasing():
    df = pl.LazyFrame({"a": [1, 2, 3, 4, 5]})
    result = monotonic_check(df, direction="increasing", strict=True)
    assert result.value == 0

    df = pl.LazyFrame({"a": [1, 2, 2, 3]})
    result = monotonic_check(df, direction="increasing", strict=True)
    assert result.value == 1  # 2->2 is not strictly increasing

    result = monotonic_check(df, direction="increasing", strict=False)
    assert result.value == 0  # 2->2 is non-decreasing

    df = pl.LazyFrame({"a": [1, 3, 2, 4]})
    result = monotonic_check(df, direction="increasing", strict=True)
    assert result.value == 1  # 3->2 is decreasing


def test_monotonic_check_decreasing():
    df = pl.LazyFrame({"a": [5, 4, 3, 2, 1]})
    result = monotonic_check(df, direction="decreasing", strict=True)
    assert result.value == 0

    df = pl.LazyFrame({"a": [5, 4, 4, 3]})
    result = monotonic_check(df, direction="decreasing", strict=True)
    assert result.value == 1  # 4->4 is not strictly decreasing

    result = monotonic_check(df, direction="decreasing", strict=False)
    assert result.value == 0  # 4->4 is non-increasing


from quivra.metrics.validity_checks import date_format_consistency


def test_date_format_consistency_valid():
    df = pl.LazyFrame({"date": ["2023-01-01", "2023-01-02"]})
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value == 100.0


def test_date_format_consistency_invalid():
    df = pl.LazyFrame({"date": ["2023-01-01", "01/02/2023"]})
    # 1 valid, 1 invalid
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value == 50.0


def test_date_format_consistency_mixed_nulls():
    df = pl.LazyFrame({"date": ["2023-01-01", None, "invalid"]})
    # Total non-null: 2. Valid: 1.
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value == 50.0


def test_date_format_consistency_datetime():
    df = pl.LazyFrame({"ts": ["2023-01-01 10:00:00", "2023-01-01 11:00:00"]})
    result = date_format_consistency(df, format="%Y-%m-%d %H:%M:%S")
    assert result.value == 100.0


def test_date_format_consistency_wrong_type():
    df = pl.LazyFrame({"num": [1, 2]})
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value is None


class TestThePatternMetricsAgreeAboutNothingToCheck:
    """They answered in OPPOSITE directions. On the same all-null column
    `regex_match` returned **0.0** - the worst possible score, "no value
    matched" - while `date_format_consistency` returned **100.0**, the best.
    `min: 100` failed one and passed the other for the same situation, and
    neither number is a statement about data that is not there.

    `regex_match` with no columns at all did not return anything: it indexed
    `names()[0]` and raised IndexError.
    """

    def _regex(self, frame):
        from quivra.metrics.validity.patterns import regex_match

        return regex_match(frame, pattern="^a$")

    def _dates(self, frame):
        from quivra.metrics.validity.patterns import date_format_consistency

        return date_format_consistency(frame, format="%Y-%m-%d")

    FRAMES = {
        "no columns": pl.LazyFrame(),
        "all-null column": pl.LazyFrame({"v": [None, None]}, schema={"v": pl.String}),
        "empty column": pl.LazyFrame({"v": []}, schema={"v": pl.String}),
    }

    @pytest.mark.parametrize("name", sorted(FRAMES))
    def test_regex_match_returns_none(self, name):
        result = self._regex(self.FRAMES[name])
        assert result.value is None
        assert result.error

    @pytest.mark.parametrize("name", sorted(FRAMES))
    def test_date_format_consistency_returns_none(self, name):
        result = self._dates(self.FRAMES[name])
        assert result.value is None
        assert result.error

    @pytest.mark.parametrize("name", sorted(FRAMES))
    def test_the_two_agree(self, name):
        """The property: siblings must not disagree about the same input."""
        assert (
            self._regex(self.FRAMES[name]).value == self._dates(self.FRAMES[name]).value
        )

    def test_no_columns_does_not_raise(self):
        """It raised IndexError from `names()[0]` - a crash, not a result."""
        assert self._regex(pl.LazyFrame()).value is None

    def test_real_data_is_unaffected(self):
        """The cases that must not move."""
        from quivra.metrics.validity.patterns import (
            date_format_consistency,
            regex_match,
        )

        assert (
            regex_match(
                pl.LazyFrame({"v": ["a1", "a2", "a3", "b"]}), pattern="^a"
            ).value
            == 75.0
        )
        assert date_format_consistency(
            pl.LazyFrame({"v": ["2024-01-01", "2024-02-01", "nope"]}),
            format="%Y-%m-%d",
        ).value == pytest.approx(66.667, abs=1e-2)


class TestRegexMatchSemanticsAreStated:
    def _match(self, values, pattern, **kwargs):
        from quivra.metrics.validity.patterns import regex_match

        return regex_match(pl.LazyFrame({"v": values}), pattern=pattern, **kwargs)

    def test_it_searches_rather_than_fullmatching(self):
        """`[0-9]{3}` matches inside "abc1234567"; anchoring is the user's job."""
        assert self._match(["abc1234567"], "[0-9]{3}").value == 100.0
        assert self._match(["abc1234567"], "^[0-9]{3}$").value == 0.0

    def test_nulls_are_skipped_not_counted_as_failures(self):
        result = self._match(["a", None, "a", None], "^a$")
        assert result.value == 100.0
        assert result.details["checked"] == 2

    def test_a_non_string_column_is_matched_against_its_text_form(self):
        """Kept, because matching the text of a date or number is a real use -
        but `details['dtype']` now says what was matched against."""
        result = self._match([1, 2, 3], "^[0-9]+$")
        assert result.value == 100.0
        assert result.details["dtype"] == "Int64"

    def test_case_insensitivity_is_a_parameter(self):
        assert self._match(["ABC"], "^abc$").value == 0.0
        assert self._match(["ABC"], "^abc$", case_sensitive=False).value == 100.0

    def test_python_regex_features_polars_rejects_still_work(self):
        """The reason the Python loop is kept. Polars' Rust regex rejects
        lookahead and backreferences with a parse error; both work here, so a
        rewrite to `str.contains` would break patterns that work today."""
        assert self._match(["foo123", "foobar"], r"^(?=.*[0-9]).+$").value == 50.0
        assert self._match(["abcabc", "abcdef"], r"(abc)\1").value == 50.0

    def test_polars_really_does_reject_them(self):
        """Guards the claim above: if Polars ever accepts these, the Python
        loop is no longer load-bearing and can be revisited."""
        frame = pl.DataFrame({"v": ["foo123"]})
        for pattern in (r"^(?=.*[0-9]).+$", r"(abc)\1"):
            with pytest.raises(Exception):
                frame.select(pl.col("v").str.contains(pattern)).item()
