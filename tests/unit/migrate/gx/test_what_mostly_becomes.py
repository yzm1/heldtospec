"""GX's `mostly`, and every value it can arrive as.

`mostly` is the whole of the unit conversion this module exists for: a
fraction in GX, a 0-100 percentage in heldtospec, and the number that decides
what a migrated check will accept. A migration is trusted precisely because
nobody re-reads its output -- the point of running it is not to write the
config by hand -- so a `mostly` that lands wrong produces a suite that looks
migrated and gates on something else.

Two defects, both found by asking what a real exported suite can contain
rather than what a well-formed one should.

**`"mostly": null` killed the whole migration.** An absent key falls back to
1.0, but a key present with a null value returns that null from `dict.get`,
so `float(None)` raised `TypeError` -- out of the top-level command, naming
no expectation and no file. Exported suites carry explicit nulls where a tool
serialised a default, and the parser passes `kwargs` through verbatim.

**Out-of-range values had no handling at all.** GX documents `mostly` as a
fraction in [0, 1]. `mostly: 50`, from someone who meant fifty percent,
became a 5000% threshold that a percentage metric can never reach, so every
migrated check on that column failed forever for a reason the config does not
show.

The direction of every fallback is the same, and it is the point of these
tests rather than an implementation detail: an unusable `mostly` becomes 1.0,
*all values must pass*. That is what an absent one means, and it is the
strictest reading available. Clamping would be the obvious alternative and is
wrong -- it sends `mostly: -0.5` to 0.0, the most permissive threshold there
is. A migration that guesses leniently hands back a suite that passes on data
the original refused, which is worse than one that fails loudly.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from heldtospec.migrate.gx.mappings import PERCENT, ExpectationMapper, _mostly
from heldtospec.migrate.gx.parser import GXParser


class TestWhatEachMostlyMeans:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (0.9, 90.0),
            (1.0, 100.0),
            (0.0, 0.0),
            (0.005, 0.5),
            ("0.75", 75.0),
        ],
    )
    def test_a_usable_fraction_becomes_its_percentage(self, value, expected):
        assert _mostly({"mostly": value}) == pytest.approx(expected)

    def test_an_absent_mostly_means_every_value_must_pass(self):
        assert _mostly({}) == PERCENT

    def test_zero_is_a_real_fraction_and_not_a_missing_one(self):
        """`0.0` is falsy, so any implementation reaching for `or` instead of
        a sentinel turns "no values need pass" into "all must"."""
        assert _mostly({"mostly": 0.0}) == 0.0

    @pytest.mark.parametrize(
        "value",
        [None, "high", "", 50, 1.5, -0.5, float("nan"), float("inf")],
        ids=["null", "word", "empty", "fifty", "1.5", "negative", "nan", "inf"],
    )
    def test_every_unusable_value_becomes_all_must_pass(self, value):
        """One rule, not a family of special cases -- and the strict end of
        the range every time."""
        assert _mostly({"mostly": value}) == PERCENT

    def test_an_unusable_value_says_so(self, caplog):
        """Silence here would leave a user with a stricter check than their
        suite asked for and no way to discover it."""
        with caplog.at_level("WARNING"):
            _mostly({"mostly": 50})

        assert "mostly" in caplog.text
        assert "50" in caplog.text

    @pytest.mark.parametrize("value", [0.0, 1.0])
    def test_the_ends_of_the_legal_range_are_silent(self, caplog, value):
        """Both bounds are inclusive, and both are ordinary. `mostly: 1.0`
        is the commonest value a suite spells out, and a warning on it would
        fire on well-formed input -- which teaches the reader to ignore the
        warnings that mean something.

        The value alone cannot show this: a mutant that excludes 1.0 from the
        range returns 100.0 for it anyway, by the strict fallback. Only the
        absence of the warning separates them."""
        with caplog.at_level("WARNING"):
            result = _mostly({"mostly": value})

        assert result == pytest.approx(value * PERCENT)
        assert caplog.text == ""

    def test_an_explicit_null_is_not_warned_about(self, caplog):
        """A null is an absent value spelled out, not a malformed one. A
        warning here would fire on well-formed exported suites."""
        with caplog.at_level("WARNING"):
            _mostly({"mostly": None})

        assert caplog.text == ""


class TestTheThresholdEachExpectationGets:
    """`mostly` reaches different metrics with different directions."""

    def test_not_null_uses_the_complement(self):
        """`mostly: 0.9` means at most 10% may be null. Reading it as `min`
        rather than as the complement inverts the check."""
        check = ExpectationMapper.map(
            "expect_column_values_to_not_be_null", {"column": "a", "mostly": 0.9}
        )

        assert check.name == "column_null_percentage"
        assert check.thresholds == {"max": pytest.approx(10.0)}

    def test_be_null_uses_the_value_itself(self):
        """The mirror image on the same metric, which is why the pair is
        worth stating together: one is `max: 100 - mostly`, the other is
        `min: mostly`, and swapping them passes on exactly the data the
        suite meant to reject."""
        check = ExpectationMapper.map(
            "expect_column_values_to_be_null", {"column": "a", "mostly": 0.9}
        )

        assert check.name == "column_null_percentage"
        assert check.thresholds == {"min": pytest.approx(90.0)}

    def test_a_null_mostly_gives_not_null_a_zero_tolerance(self):
        """The defect end to end: this used to raise rather than produce a
        threshold, and the threshold it now produces is the strict one."""
        check = ExpectationMapper.map(
            "expect_column_values_to_not_be_null", {"column": "a", "mostly": None}
        )

        assert check.thresholds == {"max": 0.0}

    def test_matching_a_regex_uses_the_value_itself(self):
        check = ExpectationMapper.map(
            "expect_column_values_to_match_regex",
            {"column": "a", "regex": "^x", "mostly": 0.8},
        )

        assert check.name == "regex_match"
        assert check.thresholds == {"min": pytest.approx(80.0)}

    def test_not_matching_a_regex_uses_the_complement(self):
        """The second of the two complement sites, and the one nothing
        reached. Added instead of subtracted it becomes `max: 180` on a
        0-100 metric -- a ceiling no data can exceed, so an expectation that
        values must *not* match migrates into a check that cannot fail."""
        check = ExpectationMapper.map(
            "expect_column_values_to_not_match_regex",
            {"column": "a", "regex": "^x", "mostly": 0.8},
        )

        assert check.name == "regex_match"
        assert check.thresholds == {"max": pytest.approx(20.0)}

    def test_the_two_regex_directions_are_not_the_same_check(self):
        """Non-vacuity for the pair: they share a metric and differ only in
        which side of it they bound, which is exactly the shape a copy-paste
        gets wrong."""
        matching = ExpectationMapper.map(
            "expect_column_values_to_match_regex",
            {"column": "a", "regex": "^x", "mostly": 0.8},
        )
        not_matching = ExpectationMapper.map(
            "expect_column_values_to_not_match_regex",
            {"column": "a", "regex": "^x", "mostly": 0.8},
        )

        assert matching.thresholds != not_matching.thresholds
        assert set(matching.thresholds) == {"min"}
        assert set(not_matching.thresholds) == {"max"}

    def test_uniqueness_uses_the_value_itself(self):
        check = ExpectationMapper.map(
            "expect_column_values_to_be_unique", {"column": "a", "mostly": 0.99}
        )

        assert check.name == "column_uniqueness_percentage"
        assert check.thresholds == {"min": pytest.approx(99.0)}

    def test_a_one_sided_range_gets_an_infinite_bound(self):
        """`range_check` needs both bounds; `None` is not something Polars
        can compare against."""
        check = ExpectationMapper.map(
            "expect_column_values_to_be_between", {"column": "a", "min_value": 5}
        )

        assert check.params["min"] == 5
        assert math.isinf(check.params["max"])

    def test_row_counts_are_absolute_and_not_scaled(self):
        """The 0-100 scaling applies to percentage metrics only. A row count
        multiplied by 100 would be a ceiling nothing reaches."""
        check = ExpectationMapper.map(
            "expect_table_row_count_to_be_between", {"min_value": 10, "max_value": 20}
        )

        assert check.thresholds == {"min": 10, "max": 20}


class TestASuiteThatUsedToCrashTheMigration:
    def test_a_null_mostly_migrates_instead_of_raising(self, tmp_path: Path):
        """Through the parser, which passes `kwargs` through verbatim -- so
        nothing between the file and `_mostly` was going to catch it."""
        suite = tmp_path / "suite.json"
        suite.write_text(
            json.dumps(
                {
                    "expectation_suite_name": "s",
                    "expectations": [
                        {
                            "expectation_type": "expect_column_values_to_not_be_null",
                            "kwargs": {"column": "a", "mostly": None},
                        }
                    ],
                }
            )
        )

        parsed = GXParser().parse_file(suite)

        assert parsed.expectations[0].kwargs["mostly"] is None

        check = ExpectationMapper.map(
            parsed.expectations[0].type, parsed.expectations[0].kwargs
        )

        assert check.thresholds == {"max": 0.0}
