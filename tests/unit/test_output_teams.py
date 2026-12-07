"""`TeamsOutput` had no test of any kind, and four defects its siblings had.

Fifth plugin caught reading violation keys that do not exist. `api.py` builds
exactly `{metric, column, value, threshold_type, threshold}`; this read
`metric_name`, `scope`, `actual_value`, `threshold_value`, so every violation
line in every Teams card was::

    **Violations:**
    • unknown: N/A >

After email.py (289), prometheus.py (297, 298) and slack.py (304). As with
Slack, the markdown-escaping gap underneath was unobservable until the keys
were fixed, because every name was replaced by the literal `unknown`.
"""

import json
import logging
import unittest.mock as mock

import polars as pl
import pytest
import requests

SECRET = "https://outlook.office.com/webhook/aaa/IncomingWebhook/XXXXsecretTOKEN"
TOKEN = "XXXXsecretTOKEN"


def _result(violations=None, passed=False):
    class Result:
        pass

    Result.passed = passed
    Result.config = None
    Result.results = pl.DataFrame(
        {"metric": ["column_null_percentage"], "value": [12.5]}
    )
    Result.violations = (
        violations
        if violations is not None
        else [
            {
                "metric": "column_null_percentage",
                "column": "col_a",
                "value": 12.5,
                "threshold_type": "max",
                "threshold": 5.0,
            }
        ]
    )
    return Result()


def _violation_line(column="col_a", metric="column_null_percentage"):
    from heldtospec.output.teams import TeamsOutput

    result = _result(
        [
            {
                "metric": metric,
                "column": column,
                "value": 1.0,
                "threshold_type": "max",
                "threshold": 0.0,
            }
        ]
    )
    blocks = [
        item["text"]
        for item in TeamsOutput()._build_violations_section(result, {})
        if item.get("type") == "TextBlock"
    ]
    return blocks[-1]


class TestTheViolationKeysMatchThePipeline:
    def test_the_fixture_keys_match_what_api_py_constructs(self):
        """Guard: pin the fixture to the producer. Four plugins were broken
        because someone wrote the consumer's names down instead."""
        import ast
        from pathlib import Path

        import heldtospec.api

        tree = ast.parse(Path(heldtospec.api.__file__).read_text(encoding="utf-8"))
        built = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict) and node.keys:
                keys = {
                    k.value
                    for k in node.keys
                    if isinstance(k, ast.Constant) and isinstance(k.value, str)
                }
                if {"metric", "threshold_type"} <= keys:
                    built = keys
                    break
        assert built == {
            "metric",
            "column",
            "value",
            "threshold_type",
            "threshold",
            # A pluggable validator's explanation - `None` for an ordinary
            # threshold violation. Finding 447: it was dropped here, so no
            # renderer could show it.
            "message",
        }

    def test_the_metric_and_column_appear(self):
        line = _violation_line()
        assert "column_null_percentage (col_a)" in line
        assert "unknown" not in line
        assert "N/A" not in line

    def test_the_actual_and_threshold_appear(self):
        from heldtospec.output.teams import TeamsOutput

        blocks = [
            item["text"]
            for item in TeamsOutput()._build_violations_section(_result(), {})
            if item.get("type") == "TextBlock"
        ]
        assert "12.5" in blocks[-1]
        assert "5.0" in blocks[-1]


class TestAdaptiveCardEscaping:
    """A TextBlock renders a markdown subset. The construct that matters is
    `[text](url)` - a clickable link in a channel a whole team reads."""

    def test_link_syntax_is_neutralised(self):
        line = _violation_line("[click here](https://evil.example.com)")
        assert "[click here]" not in line
        assert r"\[click here\]" in line

    def test_a_backslash_is_escaped_so_the_escape_cannot_be_escaped(self):
        assert r"back\\slash" in _violation_line("back\\slash")

    def test_an_ordinary_metric_name_is_untouched(self):
        """The case that must stay quiet, and the reason `_` is NOT escaped:
        every metric name contains one, so escaping it would put a backslash
        into every line of every card."""
        line = _violation_line("customer_id", metric="column_null_percentage")
        assert "column_null_percentage (customer_id)" in line
        assert "\\" not in line

    def test_emphasis_is_deliberately_left_alone(self):
        """Documented, not overlooked: a column name in italics is untidy, a
        column name that is a link is not."""
        from heldtospec.output.teams import _card_text

        assert _card_text("**bold**") == "**bold**"
        prose = " ".join(_card_text.__doc__.split())
        assert "Emphasis markers are left alone" in prose


class TestTheWebhookTokenNeverReachesTheLog:
    def test_both_office_com_forms_are_masked(self):
        from heldtospec.output.teams import _mask_webhook_url

        for url in (
            "https://tenant.webhook.office.com/webhookb2/a/IncomingWebhook/" + TOKEN,
            "https://outlook.office.com/webhook/a/IncomingWebhook/" + TOKEN,
        ):
            assert TOKEN not in _mask_webhook_url(url)

    def test_a_host_that_only_mentions_office_com_keeps_its_own_name(self):
        """The special case once matched `office.com` anywhere in the URL, so
        a relay was logged as if it were Teams."""
        from heldtospec.output.teams import _mask_webhook_url

        teams = "https://***.office.com/webhook/***"
        for url in (
            f"https://relay.example/outlook.office.com/{TOKEN}",
            "https://relay.example/?next=tenant.webhook.office.com",
            f"https://outlook.office.com.relay.example/webhook/{TOKEN}",
            f"https://evilwebhook.office.com/webhookb2/{TOKEN}",
        ):
            masked = _mask_webhook_url(url)
            assert TOKEN not in masked
            assert masked != teams, url

    def test_the_teams_hosts_are_recognised_in_any_case(self):
        from heldtospec.output.teams import _mask_webhook_url

        teams = "https://***.office.com/webhook/***"
        assert _mask_webhook_url(f"https://Outlook.Office.com/webhook/{TOKEN}") == teams
        assert (
            _mask_webhook_url(f"https://Tenant.WEBHOOK.office.com/webhookb2/{TOKEN}")
            == teams
        )

    def test_an_unparseable_url_is_still_masked(self):
        from heldtospec.output.teams import _mask_webhook_url

        assert TOKEN not in _mask_webhook_url(f"https://[outlook.office.com/{TOKEN}")

    def test_an_arbitrary_relay_host_is_masked(self):
        """The fallback was `_mask_credentials`, a no-op for path-borne
        secrets, so a proxy or relay leaked the token in full."""
        from heldtospec.output.teams import _mask_webhook_url

        assert TOKEN not in _mask_webhook_url(f"https://relay.internal/teams/{TOKEN}")

    def test_mask_credentials_alone_would_not_have_helped(self):
        from heldtospec.errors import _mask_credentials

        assert _mask_credentials(SECRET) == SECRET

    def test_a_request_failure_does_not_log_the_token(self, caplog):
        """The mask was computed and then used only for the DEBUG line."""
        import heldtospec.output.teams as teams_module

        def boom(url, **kwargs):
            raise requests.exceptions.ConnectionError(
                f"Max retries exceeded with url: {url}"
            )

        with mock.patch.object(teams_module.requests, "post", boom):
            with caplog.at_level(logging.ERROR):
                teams_module.TeamsOutput().write(_result(), {"webhook_url": SECRET})

        messages = " ".join(record.getMessage() for record in caplog.records)
        assert messages, "the failure was not logged"
        assert TOKEN not in messages, messages


class TestTheUserAgentIsDerived:
    def test_it_is_not_a_literal(self):
        import inspect

        from heldtospec import __version__
        from heldtospec.output.teams import TeamsOutput

        source = inspect.getsource(TeamsOutput._send_webhook)
        code = "\n".join(
            line for line in source.splitlines() if not line.lstrip().startswith("#")
        )
        assert "__version__" in code
        assert f'"HeldToSpec/{__version__}"' not in code


class TestTheCardIsStillValidJson:
    def test_a_full_payload_serialises(self):
        from heldtospec.output.teams import TeamsOutput

        payload = TeamsOutput()._build_message(_result(), {})
        assert json.loads(json.dumps(payload))

    def test_a_passing_result_has_no_violations_block(self):
        from heldtospec.output.teams import TeamsOutput

        payload = TeamsOutput()._build_message(_result([], passed=True), {})
        assert "Violations" not in json.dumps(payload)


def test_teams_is_registered():
    from heldtospec.output import output_registry

    assert "teams" in output_registry.list_available()


@pytest.mark.parametrize("missing", ["webhook_url"])
def test_a_missing_required_option_is_reported_not_raised(missing, caplog):
    """Consistent with the other webhook plugins: an output failure must not
    fail the validation run."""
    from heldtospec.output.teams import TeamsOutput

    with caplog.at_level(logging.ERROR):
        TeamsOutput().write(_result(), {})
    assert missing in " ".join(r.getMessage() for r in caplog.records)
