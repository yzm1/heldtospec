"""The Teams card's counts, its title, its webhook guard, and its mention.

`output/teams.py` measured 18 of 36 -- the lowest of the notification writers
-- and the survivor list was largely *the same shapes* as `output/slack.py`:
the config name and its fallbacks, three plural ternaries, the guard on
whether a violation line carries a comparison, the truncation notice and the
subtraction behind it, and the conjunction deciding whether a violations
section appears at all.

That was predicted before it was measured. Slack and Teams are two renderings
of one notification, written from the same shape, and this codebase has now
paid four times for reaching one copy of a contract and not its siblings --
`BaselineStore`'s third reader, `integrity.py`'s three divisions twice over,
the duration/memory units pair, and the SSRF guard's five untested clauses.
Fixing Slack and stopping there would have been the fifth.

The tests are written out rather than shared with the Slack file. The two
renderers produce different structures -- a `FactSet` of title/value pairs
against a list of `mrkdwn` fields -- so a shared helper would have to abstract
over exactly the part that differs, and the failure being guarded against is
one of them drifting from the other. Written twice, a drift shows up as one
file failing.

Four things are Teams' own: the webhook must be a string, present and HTTPS
before anything is sent; a configured title replaces the default rather than
being appended to it; a mention fires on failure only; and the three HTTP
responses the sender distinguishes are three different log lines.
"""

from __future__ import annotations

import logging
from unittest.mock import Mock, patch

import polars as pl
import pytest

from heldtospec.output.teams import TeamsOutput, _mask_webhook_url

PLUGIN = TeamsOutput()


class _Result:
    def __init__(
        self, *, passed: bool, violations: list, metrics: int = 1, config: object = ...
    ) -> None:
        self.passed = passed
        self.violations = violations
        self.results = pl.DataFrame(
            {"metric": ["m"] * metrics, "value": [1.0] * metrics}
        )
        if config is ...:
            self.config = Mock()
            self.config.name = "checks.yaml"
        else:
            self.config = config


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


def _facts(result: _Result) -> dict[str, str]:
    items = PLUGIN._build_summary_section(result, {})
    return {fact["title"]: fact["value"] for fact in items[0]["facts"]}


def _violation_text(count: int, cap: int) -> str:
    items = PLUGIN._build_violations_section(
        _Result(passed=False, violations=_violations(count)), {"max_violations": cap}
    )
    return "\n".join(item.get("text", "") for item in items)


class TestTheWebhookIsCheckedBeforeAnythingIsSent:
    """Three separate guards, each rejecting a different mistake."""

    def test_a_missing_url_is_refused(self):
        with pytest.raises(ValueError, match="requires 'webhook_url'"):
            PLUGIN._get_webhook_url({})

    def test_an_empty_url_is_refused(self):
        with pytest.raises(ValueError, match="requires 'webhook_url'"):
            PLUGIN._get_webhook_url({"webhook_url": ""})

    def test_a_url_that_is_not_a_string_is_refused(self):
        """A YAML `webhook_url: 12345` arrives as an int, and the message
        names the type so the reader can see what their config produced."""
        with pytest.raises(ValueError, match="must be a string"):
            PLUGIN._get_webhook_url({"webhook_url": 12345})

    def test_plain_http_is_refused(self):
        """The URL *is* the credential, so it may not travel in clear."""
        with pytest.raises(ValueError, match="must use HTTPS"):
            PLUGIN._get_webhook_url({"webhook_url": "http://x.example/hook"})

    def test_a_valid_url_is_returned_unchanged(self):
        """Non-vacuity for all four: inverting any of those guards rejects
        every good URL instead, and the notification never sends."""
        assert PLUGIN._get_webhook_url({"webhook_url": "https://x.example/hook"}) == (
            "https://x.example/hook"
        )

    def test_the_three_refusals_say_different_things(self):
        """A reader has to be able to tell which mistake they made."""
        messages = set()
        for config in ({}, {"webhook_url": 1}, {"webhook_url": "http://x/y"}):
            with pytest.raises(ValueError) as raised:
                PLUGIN._get_webhook_url(config)
            messages.add(str(raised.value))

        assert len(messages) == 3, messages


class TestMaskingAWebhookUrl:
    """Both live Teams URL forms, and anything else."""

    @pytest.mark.parametrize(
        "url",
        [
            "https://outlook.office.com/webhook/TOKEN",
            "https://tenant.webhook.office.com/webhookb2/TOKEN",
        ],
        ids=["classic", "webhookb2"],
    )
    def test_a_teams_url_is_masked_to_a_fixed_shape(self, url: str):
        masked = _mask_webhook_url(url)

        assert "TOKEN" not in masked
        assert masked == "https://***.office.com/webhook/***"

    def test_any_other_host_still_loses_its_path(self):
        """A relay or proxy is not a Teams host and must not fall through
        unmasked -- the token is a path segment either way."""
        masked = _mask_webhook_url("https://relay.example.com/hook/TOKEN")

        assert "TOKEN" not in masked
        assert "relay.example.com" in masked, "the host still identifies it"

    def test_the_two_teams_forms_are_recognised_independently(self):
        """The check is a disjunction: requiring both substrings would send
        every real webhook down the general path instead."""
        assert _mask_webhook_url("https://outlook.office.com/webhook/T") == (
            _mask_webhook_url("https://t.webhook.office.com/webhookb2/T")
        )


class TestTheTitle:
    def test_a_configured_title_replaces_the_default(self):
        message = PLUGIN._build_message(
            _Result(passed=True, violations=[]), {"title": "Nightly load"}
        )

        assert _first_text(message) == "Nightly load"

    def test_without_one_the_status_is_the_title(self):
        message = PLUGIN._build_message(_Result(passed=True, violations=[]), {})

        assert "Passed" in _first_text(message)

    def test_a_failing_run_says_so_in_the_title(self):
        message = PLUGIN._build_message(
            _Result(passed=False, violations=_violations(1)), {}
        )

        assert _first_text(message) != PLUGIN._get_title_text(
            _Result(passed=True, violations=[])
        )


def _first_text(message: dict) -> str:
    body = message["attachments"][0]["content"]["body"]
    return next(block["text"] for block in body if block.get("text"))


class TestTheCountsInTheCard:
    """Same contract as the Slack renderer, asserted against this structure."""

    def test_exactly_the_cap_is_not_truncated(self):
        assert "more violation" not in _violation_text(5, cap=5)

    def test_one_over_the_cap_reports_one_more(self):
        assert "and 1 more violation_" in _violation_text(6, cap=5)

    def test_the_remainder_is_the_difference(self):
        assert "and 15 more violations" in _violation_text(20, cap=5)

    def test_the_listed_violations_are_capped(self):
        text = _violation_text(20, cap=5)

        assert len([line for line in text.splitlines() if line.startswith("•")]) == 5

    @pytest.mark.parametrize(
        ("metrics", "expected"),
        [(1, "1 metric evaluated"), (2, "2 metrics evaluated")],
    )
    def test_the_metric_count_is_pluralised(self, metrics: int, expected: str):
        facts = _facts(
            _Result(passed=False, violations=_violations(1), metrics=metrics)
        )

        assert facts["Results"] == expected

    @pytest.mark.parametrize(
        ("count", "expected"),
        [(1, "1 threshold breached"), (2, "2 thresholds breached")],
    )
    def test_the_violation_count_is_pluralised(self, count: int, expected: str):
        facts = _facts(_Result(passed=False, violations=_violations(count), metrics=2))

        assert facts["Violations"] == expected

    def test_a_passing_run_has_no_violations_fact(self):
        assert "Violations" not in _facts(_Result(passed=True, violations=[]))


class TestWhichConfigTheCardNames:
    """Three answers, same as the Slack renderer and equally distinguishable."""

    class _Named:
        def __init__(self, name: str) -> None:
            self.name = name

    class _Nameless:
        pass

    def _source(self, config: object) -> str:
        return _facts(_Result(passed=False, violations=_violations(1), config=config))[
            "Source"
        ]

    def test_a_named_config_is_named(self):
        assert self._source(self._Named("checks.yaml")) == "checks.yaml"

    def test_a_config_with_no_name_falls_back(self):
        assert self._source(self._Nameless()) == "config.yaml"

    def test_no_config_is_a_different_answer(self):
        assert self._source(None) == "unknown"

    def test_the_three_are_distinct(self):
        answers = {
            self._source(self._Named("checks.yaml")),
            self._source(self._Nameless()),
            self._source(None),
        }

        assert len(answers) == 3, answers


class TestTheComparisonInAViolationLine:
    @staticmethod
    def _line(violation: dict) -> str:
        items = PLUGIN._build_violations_section(
            _Result(passed=False, violations=[violation]), {}
        )
        return "\n".join(item.get("text", "") for item in items).splitlines()[-1]

    def test_both_halves_present_gives_a_comparison(self):
        line = self._line(
            {"metric": "m", "value": 3, "threshold_type": "min", "threshold": 5}
        )

        assert "3" in line and "5" in line

    def test_a_type_with_no_threshold_writes_none(self):
        assert self._line(
            {"metric": "m", "threshold_type": "min", "threshold": None}
        ) == ("• m")

    def test_a_threshold_with_no_type_writes_none(self):
        assert self._line({"metric": "m", "threshold_type": "", "threshold": 5}) == (
            "• m"
        )


class TestWhenTheViolationsSectionAppears:
    """Through the whole card, not the helper.

    The conjunction joining "did it fail" to "are violations enabled" lives in
    the caller, so the helper cannot reach it. Its Slack counterpart is
    asserted the same way -- and this class was missing from the first version
    of this file, in the commit whose message was about not stopping at the
    sibling. The measurement said so; nothing else would have.
    """

    def test_a_passing_run_carries_no_violation_content(self):
        message = PLUGIN._build_message(
            _Result(passed=True, violations=[]), {"include_violations": True}
        )

        assert "threshold" not in str(message).lower()

    def test_a_failing_run_does(self):
        message = PLUGIN._build_message(
            _Result(passed=False, violations=_violations(3)),
            {"include_violations": True},
        )

        assert "metric_0" in str(message)

    def test_violations_can_be_turned_off_for_a_failing_run(self):
        message = PLUGIN._build_message(
            _Result(passed=False, violations=_violations(3)),
            {"include_violations": False},
        )

        assert "metric_0" not in str(message)


class TestWhoIsMentionedAndWhen:
    def test_a_failing_run_mentions(self):
        message = PLUGIN._build_message(
            _Result(passed=False, violations=_violations(1)),
            {"mention_on_failure": "@here"},
        )

        assert "@here" in str(message)

    def test_a_passing_run_does_not(self):
        """`mention_on_failure` names the condition. Waking a channel for a
        green run is how a channel learns to mute the alert."""
        message = PLUGIN._build_message(
            _Result(passed=True, violations=[]), {"mention_on_failure": "@here"}
        )

        assert "@here" not in str(message)

    def test_a_failing_run_with_no_mention_configured_mentions_nobody(self):
        message = PLUGIN._build_message(
            _Result(passed=False, violations=_violations(1)), {}
        )

        assert "@" not in str(message)


class TestWhatTheSenderSaysAboutEachResponse:
    """Three outcomes, three log lines. Collapsing any two hides a state an
    operator would act on differently."""

    @staticmethod
    def _log(status_code: int, caplog) -> str:
        response = Mock()
        response.status_code = status_code
        response.text = ""
        with (
            caplog.at_level(logging.INFO, logger="heldtospec"),
            patch("requests.post", return_value=response),
        ):
            PLUGIN._send_webhook("https://x.example/hook", {"a": 1}, {})
        return caplog.text

    def test_success_is_reported_as_success(self, caplog):
        assert "successfully" in self._log(200, caplog)

    def test_rate_limiting_is_named_as_rate_limiting(self, caplog):
        """429 is not a failure to fix, it is a delay to wait out, and the
        message says which."""
        text = self._log(429, caplog)

        assert "rate limited" in text
        assert "successfully" not in text

    def test_any_other_status_reports_the_number(self, caplog):
        text = self._log(500, caplog)

        assert "500" in text
        assert "rate limited" not in text
