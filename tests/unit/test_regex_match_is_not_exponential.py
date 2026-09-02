"""A config regex must not be able to hang the run.

`regex_match` handed a user-supplied pattern straight to Python's `re`, which
is not linear in the input. `^(a+)+$` against a 41-character non-matching
value took hours, and nothing could stop it: `--timeout` is cooperative and
checked between metrics, and `re` does not yield to signals mid-match, so an
outer `timeout 90` failed to kill the process too.

Measured through this metric on one row before the fix: 0.118s at 22
characters, 0.470s at 24, 1.903s at 26, 7.606s at 28 -- a clean 4x per two
characters.

Polars' Rust engine is linear and compiles that pattern, so it is tried first.
It rejects lookahead and backreferences, which is the dialect this metric
wanted `re` for, and those still fall back. The exposure is now patterns that
*both* need the dialect and backtrack catastrophically, rather than all of
them.

This was task 24.4.20 in the old task tracker -- "Audit regex patterns for
ReDoS vulnerabilities" -- never started, and found independently.
"""

import time

import polars as pl
import pytest

from heldtospec.metrics.validity.patterns import regex_match

CATASTROPHIC = r"^(a+)+$"


def test_the_catastrophic_pattern_returns_promptly():
    """41 characters took hours; the budget here is generous and still tiny."""
    frame = pl.LazyFrame({"v": ["a" * 41 + "!"] * 20})

    started = time.perf_counter()
    result = regex_match(frame, CATASTROPHIC)
    elapsed = time.perf_counter() - started

    assert result.error is None
    assert result.value == 0.0
    assert elapsed < 5.0, f"took {elapsed:.1f}s -- the backtracking is back"


def test_it_does_not_get_worse_with_length():
    """The signature of the defect was 4x per two added characters."""

    def timed(length):
        frame = pl.LazyFrame({"v": ["a" * length + "!"]})
        started = time.perf_counter()
        regex_match(frame, CATASTROPHIC)
        return time.perf_counter() - started

    short, long = timed(20), timed(40)

    # Twenty more characters multiplied the old implementation by ~2^10.
    assert long < short + 1.0, f"20 chars -> {short:.3f}s, 40 -> {long:.3f}s"


@pytest.mark.parametrize(
    ("pattern", "values", "expected"),
    [
        # Polars rejects both of these; they must still work.
        (r"^(?=.*[0-9]).+$", ["abc1", "abcd"], 50.0),
        (r"(abc)\1", ["abcabc", "abc"], 50.0),
    ],
)
def test_the_dialect_polars_cannot_compile_still_works(pattern, values, expected):
    assert regex_match(pl.LazyFrame({"v": values}), pattern).value == expected


@pytest.mark.parametrize(
    ("pattern", "values", "expected"),
    [
        (r"^[A-Z]{3}$", ["ABC", "abc", "AB"], 33.33),
        (r"[0-9]{3}", ["abc1234567", "xyz"], 50.0),  # searches, not fullmatch
    ],
)
def test_ordinary_patterns_are_unchanged(pattern, values, expected):
    assert regex_match(pl.LazyFrame({"v": values}), pattern).value == expected


def test_case_insensitivity_survives_the_polars_path():
    result = regex_match(
        pl.LazyFrame({"v": ["ABC", "abc", "xyz"]}), r"^abc$", case_sensitive=False
    )

    assert result.value == 66.67


def test_non_string_columns_are_still_matched_as_text():
    """Documented behaviour: an Int64 column is matched against str(value)."""
    result = regex_match(pl.LazyFrame({"v": [1, 22, 333]}), r"^[0-9]+$")

    assert result.value == 100.0
    assert result.details["dtype"] == "Int64"


def test_nulls_are_still_skipped_and_an_empty_column_refused():
    assert regex_match(pl.LazyFrame({"v": ["ab", None, "cd"]}), r"^a").value == 50.0

    empty = regex_match(
        pl.LazyFrame({"v": [None, None]}, schema={"v": pl.String}), r"^a"
    )
    assert empty.value is None
    assert "No non-null values" in empty.error
