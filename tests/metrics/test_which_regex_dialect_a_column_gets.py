"""`regex_match` runs two regex engines, and the column's dtype picks which.

The metric hands the pattern to Polars where Rust will compile it, because
Rust's engine is linear in the input and a user-supplied pattern given to
Python's `re` can backtrack for hours -- `^(a+)+$` against a 41-character
value, interruptible by neither `--timeout` nor Ctrl-C. That protection is the
reason the Polars path exists and is worth keeping.

But the choice is not made per pattern. It is made by
`any(not isinstance(value, str) for value in values)`: **a column of strings
goes to Rust and a column of anything else goes to Python**, because
non-string values are matched against `str(value)` and the coercion is kept in
Python deliberately. So the engine rides along with the dtype.

The two engines are not the same dialect, and mutation is what showed it. The
guard's condition survived, which looked like the two paths agreeing -- and
they do agree for every pattern the tests used. They do not agree in general:

    [[:digit:]]   String column of "123", "456"   ->  100.0
    [[:digit:]]   Int64  column of  123 ,  456    ->    0.0

Rust supports POSIX character classes; Python's `re` reads `[[:digit:]]` as a
nested set and matches none of it. The mirror case is `a$` against a value
ending in a newline: Python's `$` matches before a trailing newline and Rust's
does not.

This file pins the behaviour as it stands, with both dialects' answers
asserted, so the difference is visible rather than latent. Which dialect the
metric should promise is a decision recorded in `docs/TESTING_STRATEGY.md`,
not one a test can make: always using `re` gives up the linear-time guarantee
the fallback was built for, and always using Rust means casting dates and
numbers to text by Polars' rules rather than Python's `str()`.
"""

from __future__ import annotations

import re
import warnings

import polars as pl
import pytest

from heldtospec.metrics.validity.patterns import _count_matches, regex_match


def _match(values: list, pattern: str, **kwargs):
    return regex_match(
        pl.LazyFrame({"v": pl.Series("v", values)}), pattern=pattern, **kwargs
    )


class TestTheEngineFollowsTheDtype:
    """Which path a column takes, stated as the observable difference."""

    def test_a_string_column_gets_rusts_dialect(self):
        """POSIX classes compile in Rust."""
        result = _match(["123", "456"], "[[:digit:]]")

        assert result.value == 100.0
        assert result.details["dtype"] == "String"

    def test_a_numeric_column_gets_pythons(self):
        """The same pattern, the same characters once coerced, no matches --
        because `re` reads `[[:digit:]]` as a nested set instead."""
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)
            result = _match([123, 456], "[[:digit:]]")

        assert result.value == 0.0
        assert result.details["dtype"] == "Int64"

    def test_and_a_pattern_both_engines_share_agrees_across_dtypes(self):
        """Non-vacuity: the split above is about the dialect, not about the
        coercion. `^[0-9]+$` means the same thing to both."""
        assert _match(["123", "456"], "^[0-9]+$").value == 100.0
        assert _match([123, 456], "^[0-9]+$").value == 100.0


class TestWhereTheTwoDialectsDisagree:
    """Exercised through `_count_matches`, which is where the choice is made.

    Calling it directly is the only way to hold the same values against both
    engines: through the metric, the values decide the engine.
    """

    VALUES = ["a\n", "a"]
    PATTERN = "a$"

    def test_rust_anchors_at_the_end_of_the_text(self):
        matches = _count_matches(
            self.VALUES, self.PATTERN, re.compile(self.PATTERN), True
        )

        assert matches == 1, "only the value with no trailing newline"

    def test_python_anchors_before_a_trailing_newline(self):
        """One non-string value is enough to send the whole column to `re`,
        and it changes the answer for the string values beside it."""
        matches = _count_matches(
            [*self.VALUES, 1], self.PATTERN, re.compile(self.PATTERN), True
        )

        assert matches == 2, "both string values, by Python's reading of `$`"

    def test_the_added_value_is_not_itself_a_match(self):
        """Non-vacuity: the extra match comes from the dialect change, not
        from the value that caused it."""
        assert re.compile(self.PATTERN).search("1") is None


class TestThePatternsRustCannotCompile:
    """The fallback's original purpose, which must keep working."""

    @pytest.mark.parametrize(
        "pattern", ["^(?=.*[0-9]).+$", r"(abc)\1"], ids=["lookahead", "backreference"]
    )
    def test_a_pattern_rust_rejects_still_answers(self, pattern: str):
        values = ["abc1", "abcabc"]

        result = _match(values, pattern)

        assert result.error is None
        assert result.value is not None

    def test_rust_really_does_reject_them(self):
        """Non-vacuity: if Polars started accepting these, the rows above
        would be testing the fast path and calling it the fallback."""
        for pattern in ("^(?=.*[0-9]).+$", r"(abc)\1"):
            with pytest.raises(Exception):
                pl.Series("v", ["abc1"], dtype=pl.String).str.contains(pattern)


class TestWhatTheMetricPromisesRegardlessOfEngine:
    """The contract the docstring states, which neither path may break."""

    def test_it_searches_rather_than_fullmatches(self):
        assert _match(["abc1234567"], "[0-9]{3}").value == 100.0

    def test_nulls_are_skipped_not_failed(self):
        """The denominator is the non-null values."""
        result = _match(["abc", None, "abd"], "^abc$")

        assert result.value == 50.0
        assert result.details["checked"] == 2

    def test_case_insensitivity_is_honoured_on_both_paths(self):
        assert _match(["ABC"], "^abc$", case_sensitive=False).value == 100.0
        assert _match(["ABC"], "^abc$").value == 0.0

    def test_the_dtype_that_was_matched_against_is_recorded(self):
        """The only signal a reader has about which coercion -- and now which
        dialect -- their pattern met."""
        assert _match(["1"], "1").details["dtype"] == "String"
        assert _match([1], "1").details["dtype"] == "Int64"
