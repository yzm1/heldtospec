"""The counts in a Slack notification, and the sentence that reports them.

A Slack message is read by a whole channel and acted on without opening the
run. Its numbers are the entire content: how many metrics were evaluated, how
many thresholds broke, and how many more there are than the message could fit.

The existing truncation test asserts `"more violation" in text`. That is true
of "and 0 more violation", of "and 25 more violations", of any number at all --
it proves the notice appeared, not that the notice is right. Mutation confirms
it: the subtraction that computes the remainder could become an addition, and
the comparison that decides whether to print the notice at all could fire when
nothing was truncated, and that assertion still holds.

This is the third instance in this codebase of the same weakness, after a
duration test that could not fail for its own property and a redaction test
satisfied by destroying the message. The shape is constant: **the assertion
proves the mechanism fired, not that its output is true.**

Plurals are here for the same reason and are not cosmetic. "1 metrics
evaluated" in a channel is the kind of detail that makes a reader distrust the
rest of the number, and every one of the three is a separate ternary that
mutation left free.
"""

from __future__ import annotations

from unittest.mock import Mock

import polars as pl
import pytest

from heldtospec.output.slack import SlackOutput

PLUGIN = SlackOutput()


class _Result:
    """The minimum a notification reads. Built rather than mocked wholesale,
    so an attribute that stops being consulted fails a test rather than
    silently answering."""

    def __init__(self, *, passed: bool, violations: list, metrics: int = 1) -> None:
        self.passed = passed
        self.violations = violations
        self.results = pl.DataFrame(
            {"metric": ["m"] * metrics, "value": [1.0] * metrics}
        )
        self.config = Mock()
        self.config.name = "checks.yaml"


def _violations(count: int) -> list[dict]:
    return [
        {
            "metric": f"metric_{i}",
            "column": f"column_{i}",
            "value": i,
            "threshold_type": "min",
            "threshold": i + 10,
        }
        for i in range(count)
    ]


def _violation_text(count: int, cap: int) -> str:
    section = PLUGIN._build_violations_section(
        _Result(passed=False, violations=_violations(count)), {"max_violations": cap}
    )
    return section["text"]["text"]


class TestTheTruncationNotice:
    """How many more there are, and whether to say so at all."""

    def test_exactly_the_cap_is_not_truncated(self):
        """Nothing was left out, so there is no notice. Widening the
        comparison prints "and 0 more violations" under a complete list."""
        assert "more violation" not in _violation_text(5, cap=5)

    def test_one_over_the_cap_reports_exactly_one_more(self):
        assert _violation_text(6, cap=5).endswith("_... and 1 more violation_")

    def test_the_remainder_is_the_difference_not_the_sum(self):
        """Twenty violations shown five at a time leaves fifteen, not
        twenty-five. An addition here inflates every truncated report."""
        assert "and 15 more violations" in _violation_text(20, cap=5)

    def test_under_the_cap_says_nothing(self):
        assert "more violation" not in _violation_text(4, cap=5)

    def test_the_listed_violations_are_capped_too(self):
        """Non-vacuity for the remainder: the notice has to be counting
        something that was actually withheld."""
        text = _violation_text(20, cap=5)
        listed = [line for line in text.splitlines() if line.startswith("•")]

        assert len(listed) == 5

    @pytest.mark.parametrize(
        ("count", "cap", "expected"),
        [(6, 5, "1 more violation_"), (7, 5, "2 more violations_")],
        ids=["one more", "two more"],
    )
    def test_the_notice_agrees_with_itself_on_number(self, count, cap, expected):
        """Singular for one, plural for the rest -- a separate ternary from
        the two in the summary, and free in the same way."""
        assert _violation_text(count, cap).endswith(f"_... and {expected}")


class TestThePluralsInTheSummary:
    """Two more ternaries, each reporting a different count."""

    @staticmethod
    def _fields(*, metrics: int, violations: int) -> dict[str, str]:
        section = PLUGIN._build_summary_section(
            _Result(
                passed=violations == 0,
                violations=_violations(violations),
                metrics=metrics,
            ),
            {},
        )
        return {
            field["text"].split(":*")[0].lstrip("*"): field["text"]
            for field in section["fields"]
        }

    def test_one_metric_is_singular(self):
        assert "1 metric evaluated" in self._fields(metrics=1, violations=1)["Results"]

    def test_two_metrics_are_plural(self):
        assert "2 metrics evaluated" in self._fields(metrics=2, violations=1)["Results"]

    def test_one_violation_is_singular(self):
        assert (
            "1 threshold breached"
            in (self._fields(metrics=2, violations=1)["Violations"])
        )

    def test_two_violations_are_plural(self):
        assert (
            "2 thresholds breached"
            in (self._fields(metrics=2, violations=2)["Violations"])
        )

    def test_a_passing_run_reports_no_violation_field_at_all(self):
        """Not "0 thresholds breached": the field is absent, so a reader
        scanning for it learns something from its absence."""
        assert "Violations" not in self._fields(metrics=2, violations=0)


class TestWhichConfigTheMessageNames:
    """The `*Source:*` line, and its three fallbacks.

    A channel receiving alerts from several pipelines needs this line to tell
    them apart, and it degrades through three states rather than one. The
    distinction between them is the point: "unknown" means no config reached
    the notification at all, while "config.yaml" means one did and could not
    name itself. Collapsing them loses the difference between a plumbing bug
    and an unnamed file.
    """

    class _Named:
        def __init__(self, name: str) -> None:
            self.name = name

    class _Nameless:
        """A config object with no `name` at all -- what a plugin or an older
        model can hand over."""

    @staticmethod
    def _source(config: object) -> str:
        result = _Result(passed=False, violations=_violations(1))
        result.config = config
        section = PLUGIN._build_summary_section(result, {})
        return next(
            field["text"]
            for field in section["fields"]
            if field["text"].startswith("*Source")
        )

    def test_a_named_config_is_named(self):
        assert "checks.yaml" in self._source(self._Named("checks.yaml"))

    def test_a_config_with_no_name_attribute_falls_back(self):
        """Loosening the conjunction reads `.name` off an object that has
        none, which raises out of building a notification -- so a run that
        already failed also fails to report."""
        assert "config.yaml" in self._source(self._Nameless())

    def test_a_config_whose_name_is_empty_falls_back_too(self):
        assert "config.yaml" in self._source(self._Named(""))

    def test_no_config_at_all_is_a_different_answer(self):
        """Not the same fallback: nothing reached the notification."""
        assert "unknown" in self._source(None)

    def test_the_three_answers_are_distinct(self):
        """Stated as a set, so two of them collapsing fails here even if each
        row above still happens to match."""
        answers = {
            self._source(self._Named("checks.yaml")),
            self._source(self._Nameless()),
            self._source(None),
        }

        assert len(answers) == 3, answers


class TestTheComparisonInAViolationLine:
    """`value < threshold` is only written when both halves exist."""

    @staticmethod
    def _line(violation: dict) -> str:
        section = PLUGIN._build_violations_section(
            _Result(passed=False, violations=[violation]), {}
        )
        return section["text"]["text"].splitlines()[-1]

    def test_both_halves_present_gives_a_comparison(self):
        line = self._line(
            {"metric": "m", "value": 3, "threshold_type": "min", "threshold": 5}
        )

        assert "3" in line and "5" in line

    def test_a_type_with_no_threshold_writes_no_comparison(self):
        """Loosening the conjunction prints `value < ` with nothing after it:
        a sentence that stops mid-comparison, which reads as a truncated
        message rather than as a missing field."""
        line = self._line({"metric": "m", "threshold_type": "min", "threshold": None})

        assert line == "• m"

    def test_a_threshold_with_no_type_writes_no_comparison(self):
        """The other half. Without a type there is no symbol to put between
        the two numbers."""
        line = self._line({"metric": "m", "threshold_type": "", "threshold": 5})

        assert line == "• m"

    def test_the_metric_is_named_either_way(self):
        """Non-vacuity: the line is not simply empty when the comparison is
        withheld."""
        for violation in (
            {"metric": "m", "threshold_type": "min", "threshold": None},
            {"metric": "m", "threshold_type": "", "threshold": 5},
        ):
            assert "m" in self._line(violation)


class TestWhenTheViolationsSectionAppears:
    """A passing run must not carry one, whatever the configuration says."""

    def test_a_passing_run_has_no_violations_section(self):
        section = PLUGIN._build_violations_section(
            _Result(passed=True, violations=[]), {}
        )

        assert section is None

    def test_a_failing_run_does(self):
        """Non-vacuity."""
        section = PLUGIN._build_violations_section(
            _Result(passed=False, violations=_violations(2)), {}
        )

        assert section is not None

    def test_the_message_for_a_passing_run_carries_no_violation_block(self):
        """Through the whole payload, since that is where the `and` joining
        "did it fail" to "are violations enabled" actually lives."""
        blocks = PLUGIN._build_message(
            _Result(passed=True, violations=[]), {"include_violations": True}
        )
        rendered = str(blocks)

        assert "threshold" not in rendered.lower()

    def test_and_a_failing_one_does(self):
        blocks = PLUGIN._build_message(
            _Result(passed=False, violations=_violations(3)),
            {"include_violations": True},
        )

        assert "metric_0" in str(blocks)

    def test_violations_can_be_turned_off_for_a_failing_run(self):
        blocks = PLUGIN._build_message(
            _Result(passed=False, violations=_violations(3)),
            {"include_violations": False},
        )

        assert "metric_0" not in str(blocks)
