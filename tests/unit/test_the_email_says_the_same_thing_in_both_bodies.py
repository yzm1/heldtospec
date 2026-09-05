"""An email has two bodies, and they must agree.

`output/email.py` sends a `multipart/alternative`: a plain-text body and an
HTML one, and the recipient's client picks. Whichever they see is the whole
message as far as they are concerned.

The module measured 28 of 39, and what makes its survivor list distinctive is
that almost every shape appears **twice** -- the violations-section guard, the
comparison guard, the truncation notice and the subtraction behind it, once in
`_build_text_violations` and once in `_build_html_violations`. Two copies of
one contract in a single file.

That is the pattern this codebase has now paid for five times, and here it
suggests its own remedy. Rather than asserting each body separately and hoping
neither is forgotten -- which is exactly what happened to the Teams renderer
one commit ago -- **the two bodies are cross-checked against each other.** If
the text says fifteen more violations and the HTML says twenty-five, one of
them is wrong whichever is right, and no single-sided assertion can see it.
The absolute values are pinned once; the agreement is pinned for every case.

The HTML body escapes what the text body does not, so the comparison is over
extracted numbers and presence, not over raw strings. Where they legitimately
differ -- markup, escaping -- the difference is asserted rather than ignored.
"""

from __future__ import annotations

import html as html_module
import re
from unittest.mock import Mock

import polars as pl
import pytest

from heldtospec.output.email import EmailOutput

PLUGIN = EmailOutput()

SMTP = {
    "smtp_host": "smtp.example.com",
    "from_address": "alerts@example.com",
    "to_addresses": ["oncall@example.com"],
}


class _Result:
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


def _text(count: int, cap: int) -> str:
    return "\n".join(
        PLUGIN._build_text_violations(
            _Result(passed=False, violations=_violations(count)),
            {"max_violations": cap},
        )
    )


def _html(count: int, cap: int) -> str:
    return "\n".join(
        PLUGIN._build_html_violations(
            _Result(passed=False, violations=_violations(count)),
            {"max_violations": cap},
        )
    )


def _remaining(body: str) -> int | None:
    match = re.search(r"and (\d+) more", body)
    return int(match.group(1)) if match else None


#: Shapes worth checking on both sides: under, exactly at, and over the cap.
SHAPES = [(4, 5), (5, 5), (6, 5), (20, 5), (11, 10)]


class TestTheTwoBodiesAgree:
    """Each is an oracle for the other, which no single-sided test provides."""

    @pytest.mark.parametrize(("count", "cap"), SHAPES, ids=str)
    def test_they_report_the_same_number_withheld(self, count: int, cap: int):
        assert _remaining(_text(count, cap)) == _remaining(_html(count, cap))

    @pytest.mark.parametrize(("count", "cap"), SHAPES, ids=str)
    def test_they_list_the_same_violations(self, count: int, cap: int):
        text, markup = _text(count, cap), _html(count, cap)

        for index in range(count):
            name = f"metric_{index}"
            assert (name in text) == (name in markup), name

    @pytest.mark.parametrize(("count", "cap"), SHAPES, ids=str)
    def test_they_agree_on_whether_anything_was_withheld(self, count: int, cap: int):
        assert ("more violation" in _text(count, cap)) == (
            "more violation" in _html(count, cap)
        )

    def test_the_shapes_exercise_both_answers(self):
        """Non-vacuity: a table where nothing is ever truncated makes every
        agreement above trivially true."""
        answers = {_remaining(_text(count, cap)) is None for count, cap in SHAPES}

        assert answers == {True, False}


class TestTheNumbersThemselves:
    """Agreement is not correctness; one of the two is pinned absolutely."""

    def test_exactly_the_cap_withholds_nothing(self):
        assert _remaining(_text(5, cap=5)) is None
        assert _remaining(_html(5, cap=5)) is None

    def test_one_over_the_cap_withholds_one(self):
        assert _remaining(_text(6, cap=5)) == 1

    def test_the_remainder_is_the_difference(self):
        assert _remaining(_text(20, cap=5)) == 15
        assert _remaining(_html(20, cap=5)) == 15

    def test_the_listed_violations_are_capped(self):
        listed = [line for line in _text(20, cap=5).splitlines() if "metric_" in line]

        assert len(listed) == 5


class TestWhereTheBodiesLegitimatelyDiffer:
    """Asserted rather than ignored, so "they agree" stays meaningful."""

    def test_only_the_html_body_escapes(self):
        dangerous = [
            {
                "metric": "<script>alert(1)</script>",
                "value": 1,
                "threshold_type": "min",
                "threshold": 2,
            }
        ]
        text = "\n".join(
            PLUGIN._build_text_violations(
                _Result(passed=False, violations=dangerous), {}
            )
        )
        markup = "\n".join(
            PLUGIN._build_html_violations(
                _Result(passed=False, violations=dangerous), {}
            )
        )

        assert "<script>" in text, "plain text has nothing to escape into"
        assert "<script>" not in markup
        assert html_module.escape("<script>alert(1)</script>") in markup


class TestTheComparisonLine:
    """One guard per body, and both need both halves."""

    @pytest.mark.parametrize("builder", ["text", "html"])
    def test_both_halves_present_gives_a_comparison(self, builder: str):
        violation = {"metric": "m", "value": 3, "threshold_type": "min", "threshold": 5}
        body = _body(builder, [violation])

        assert "3" in body and "5" in body

    @pytest.mark.parametrize("builder", ["text", "html"])
    def test_a_type_with_no_threshold_writes_no_comparison(self, builder: str):
        body = _body(
            builder, [{"metric": "m", "threshold_type": "min", "threshold": None}]
        )

        assert "Actual:" not in body

    @pytest.mark.parametrize("builder", ["text", "html"])
    def test_a_threshold_with_no_type_writes_no_comparison(self, builder: str):
        body = _body(builder, [{"metric": "m", "threshold_type": "", "threshold": 5}])

        assert "Actual:" not in body

    @pytest.mark.parametrize("builder", ["text", "html"])
    def test_the_metric_is_still_named(self, builder: str):
        body = _body(builder, [{"metric": "lonely_metric", "threshold_type": ""}])

        assert "lonely_metric" in body


def _body(builder: str, violations: list[dict]) -> str:
    result = _Result(passed=False, violations=violations)
    parts = (
        PLUGIN._build_text_violations(result, {})
        if builder == "text"
        else PLUGIN._build_html_violations(result, {})
    )
    return "\n".join(parts)


class TestWhenTheViolationsSectionAppearsAtAll:
    """The conjunction lives in each body builder, so both are checked --
    which is the omission that survived the Teams commit one before this."""

    @pytest.mark.parametrize("build", ["_build_text_body", "_build_html_body"])
    def test_a_passing_run_carries_no_violations(self, build: str):
        body = getattr(PLUGIN, build)(
            _Result(passed=True, violations=[]), {"include_violations": True}
        )

        assert "metric_0" not in body

    @pytest.mark.parametrize("build", ["_build_text_body", "_build_html_body"])
    def test_a_failing_run_does(self, build: str):
        body = getattr(PLUGIN, build)(
            _Result(passed=False, violations=_violations(2)),
            {"include_violations": True},
        )

        assert "metric_0" in body

    @pytest.mark.parametrize("build", ["_build_text_body", "_build_html_body"])
    def test_they_can_be_turned_off(self, build: str):
        body = getattr(PLUGIN, build)(
            _Result(passed=False, violations=_violations(2)),
            {"include_violations": False},
        )

        assert "metric_0" not in body


class TestTheConfigIsCheckedBeforeConnecting:
    def test_a_missing_recipient_list_is_refused(self):
        with pytest.raises(ValueError, match="to_addresses"):
            PLUGIN._validate_config({"smtp_host": "h", "from_address": "a@b.c"})

    def test_a_single_address_written_as_a_string_is_refused(self):
        """The commonest config mistake: `to_addresses: oncall@example.com`.
        A bare string is iterable, so accepting it would address the message
        one character at a time."""
        with pytest.raises(ValueError, match="as a list"):
            PLUGIN._validate_config(
                {"smtp_host": "h", "from_address": "a@b.c", "to_addresses": "a@b.c"}
            )

    def test_an_empty_list_is_refused(self):
        with pytest.raises(ValueError, match="to_addresses"):
            PLUGIN._validate_config(
                {"smtp_host": "h", "from_address": "a@b.c", "to_addresses": []}
            )

    def test_a_real_list_is_accepted(self):
        """Non-vacuity: inverting the guard rejects every valid config."""
        assert PLUGIN._validate_config(dict(SMTP))["smtp_port"] == 587


class TestWhenItAuthenticates:
    """Both halves of a credential, or neither.

    A half-configured credential -- a username with no password, which is what
    an unset environment variable leaves behind -- must not be sent. Loosening
    the conjunction hands `smtp.login` a `None` and turns a missing
    configuration value into a stack trace from inside smtplib, at the point
    where the notification about a failed run is being delivered.
    """

    @staticmethod
    def _login_calls(**credentials) -> list:
        from unittest.mock import MagicMock, patch

        smtp = MagicMock()
        config = {**SMTP, **credentials}
        settings = PLUGIN._validate_config(dict(config))
        message = PLUGIN._build_message(
            _Result(passed=True, violations=[]), config, settings
        )

        with patch("smtplib.SMTP", return_value=smtp):
            PLUGIN._send_email(message, settings, config)

        return smtp.login.call_args_list

    def test_both_credentials_present_logs_in(self):
        calls = self._login_calls(smtp_username="u", smtp_password="p")

        assert len(calls) == 1
        assert calls[0].args == ("u", "p")

    def test_a_username_with_no_password_does_not(self):
        assert self._login_calls(smtp_username="u") == []

    def test_a_password_with_no_username_does_not(self):
        assert self._login_calls(smtp_password="p") == []

    def test_neither_does_not(self):
        assert self._login_calls() == []

    def test_the_message_is_sent_either_way(self):
        """Non-vacuity, and the behaviour that matters: an unauthenticated
        relay is a normal configuration, so withholding the login must not
        withhold the mail."""
        from unittest.mock import MagicMock, patch

        smtp = MagicMock()
        settings = PLUGIN._validate_config(dict(SMTP))
        message = PLUGIN._build_message(
            _Result(passed=True, violations=[]), SMTP, settings
        )

        with patch("smtplib.SMTP", return_value=smtp):
            PLUGIN._send_email(message, settings, SMTP)

        assert smtp.send_message.call_count == 1


class TestTheSubject:
    @staticmethod
    def _subject(config: dict, *, passed: bool) -> str:
        smtp = PLUGIN._validate_config(dict(SMTP))
        message = PLUGIN._build_message(
            _Result(passed=passed, violations=[]), {**SMTP, **config}, smtp
        )
        return message["Subject"]

    def test_a_configured_subject_is_used_as_written(self):
        assert self._subject({"subject": "Nightly load"}, passed=True) == "Nightly load"

    def test_without_one_the_outcome_is_the_subject(self):
        assert "PASSED" in self._subject({}, passed=True)
        assert "FAILED" in self._subject({}, passed=False)

    def test_the_two_outcomes_read_differently(self):
        """An inbox rule sorts on this line."""
        assert self._subject({}, passed=True) != self._subject({}, passed=False)
