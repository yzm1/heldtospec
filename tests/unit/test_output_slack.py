"""Unit tests for Slack webhook output plugin."""

from unittest.mock import Mock, patch

import polars as pl
import pytest
import requests

from heldtospec.output.registry import output_registry
from heldtospec.output.slack import SlackOutput, _mask_webhook_url


# Mock ValidationResult to match api.py structure
class MockValidationResult:
    def __init__(
        self,
        passed=True,
        df=None,
        violations=None,
        exit_code=0,
        config_name="test_config.yaml",
    ):
        self.passed = passed
        if df is None:
            self.results = pl.DataFrame({"metric": ["row_count"], "value": [100.0]})
        else:
            self.results = df
        self.violations = violations or []
        self.exit_code = exit_code
        # Mock config object
        self.config = Mock()
        self.config.name = config_name


@pytest.fixture
def success_result():
    """Validation result with no violations."""
    df = pl.DataFrame(
        {
            "metric": ["row_count", "completeness", "uniqueness"],
            "value": [1000.0, 0.98, 1.0],  # All floats to avoid mixed types
            "column": [None, "customer_id", "order_id"],
        }
    )
    return MockValidationResult(passed=True, df=df, violations=[])


@pytest.fixture
def failure_result():
    """Validation result with violations.

    The keys here are the ones `api.py` actually builds - metric, column,
    value, threshold_type, threshold. This fixture originally used
    `metric_name`/`scope`/`actual_value`/`threshold_value`, copied from what
    slack.py *read* rather than what the pipeline *emits*, so the tests below
    passed while every real Slack message said `• unknown: N/A >`.
    Finding 304; the same mistake this audit made once itself, in email.py.
    """
    df = pl.DataFrame(
        {
            "metric": ["row_count", "completeness", "uniqueness"],
            "value": [450.0, 0.85, 0.98],  # All floats to avoid mixed types
            "column": [None, "customer_id", "order_id"],
        }
    )
    violations = [
        {
            "metric": "completeness",
            "column": "orders.customer_id",
            "value": 0.85,
            "threshold_type": "min",
            "threshold": 0.95,
        },
        {
            "metric": "uniqueness",
            "column": "orders.order_id",
            "value": 0.98,
            "threshold_type": "min",
            "threshold": 1.0,
        },
        {
            "metric": "row_count",
            "column": "orders",
            "value": 450,
            "threshold_type": "min",
            "threshold": 500,
        },
    ]
    return MockValidationResult(passed=False, df=df, violations=violations, exit_code=1)


def test_slack_registered_in_registry():
    """Verify Slack plugin is registered."""
    available = output_registry.list_available()
    assert "slack" in available


def test_mask_webhook_url():
    """Test webhook URL masking for secure logging."""
    slack_url = "https://hooks.slack.com/services/T123/B456/xyz789"
    masked = _mask_webhook_url(slack_url)
    assert "hooks.slack.com" in masked
    assert "T123" not in masked
    assert "B456" not in masked
    assert "xyz789" not in masked
    assert masked == "https://hooks.slack.com/services/***"


def test_webhook_url_required(caplog):
    """Test that webhook_url is required in config."""
    plugin = SlackOutput()
    df = pl.DataFrame({"metric": ["row_count"], "value": [100.0]})
    result = MockValidationResult(passed=True, df=df)

    plugin.write(result, {})

    # Should log error (not raise, since outputs are best-effort)
    assert "requires 'webhook_url'" in caplog.text


def test_webhook_url_must_be_https(caplog):
    """Test that webhook_url must use HTTPS."""
    plugin = SlackOutput()
    df = pl.DataFrame({"metric": ["row_count"], "value": [100.0]})
    result = MockValidationResult(passed=True, df=df)

    plugin.write(result, {"webhook_url": "http://hooks.slack.com/services/T/B/X"})

    # Should log error (not raise, since outputs are best-effort)
    assert "must use HTTPS" in caplog.text


@patch("heldtospec.output.slack.requests.post")
def test_success_notification_sent(mock_post, success_result):
    """Test that success notifications are sent when enabled."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    plugin = SlackOutput()
    config = {
        "webhook_url": "https://hooks.slack.com/services/T/B/X",
        "notify_on_success": True,
    }

    plugin.write(success_result, config)

    # Verify POST was called
    assert mock_post.called
    call_args = mock_post.call_args

    # Verify URL
    assert call_args[0][0] == "https://hooks.slack.com/services/T/B/X"

    # Verify payload structure
    payload = call_args[1]["json"]
    assert "blocks" in payload
    assert len(payload["blocks"]) > 0

    # Verify header contains success indicator
    header_block = payload["blocks"][0]
    assert header_block["type"] == "header"
    assert (
        "✅" in header_block["text"]["text"] or "Passed" in header_block["text"]["text"]
    )


@patch("heldtospec.output.slack.requests.post")
def test_failure_notification_sent(mock_post, failure_result):
    """Test that failure notifications are sent."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    plugin = SlackOutput()
    config = {
        "webhook_url": "https://hooks.slack.com/services/T/B/X",
        "notify_on_failure": True,
    }

    plugin.write(failure_result, config)

    assert mock_post.called
    payload = mock_post.call_args[1]["json"]

    # Verify failure indicator in header
    header_block = payload["blocks"][0]
    assert (
        "❌" in header_block["text"]["text"] or "Failed" in header_block["text"]["text"]
    )


@patch("heldtospec.output.slack.requests.post")
def test_success_notification_skipped_when_disabled(mock_post, success_result):
    """Test that success notifications can be disabled."""
    plugin = SlackOutput()
    config = {
        "webhook_url": "https://hooks.slack.com/services/T/B/X",
        "notify_on_success": False,
    }

    plugin.write(success_result, config)

    # Verify POST was NOT called
    assert not mock_post.called


@patch("heldtospec.output.slack.requests.post")
def test_failure_notification_always_sent(mock_post, failure_result):
    """Test that failure notifications are always sent by default."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    plugin = SlackOutput()
    config = {
        "webhook_url": "https://hooks.slack.com/services/T/B/X",
        "notify_on_success": False,  # Only affects success
    }

    plugin.write(failure_result, config)

    assert mock_post.called


@patch("heldtospec.output.slack.requests.post")
def test_violations_included_in_message(mock_post, failure_result):
    """Test that violation details are included in failure messages."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    plugin = SlackOutput()
    config = {
        "webhook_url": "https://hooks.slack.com/services/T/B/X",
        "include_violations": True,
    }

    plugin.write(failure_result, config)

    payload = mock_post.call_args[1]["json"]

    # Find violations block (should be a section with mrkdwn text)
    violations_text = None
    for block in payload["blocks"]:
        if block.get("type") == "section" and "text" in block:
            text_content = block["text"].get("text", "")
            if "Violations:" in text_content or "completeness" in text_content:
                violations_text = text_content
                break

    assert violations_text is not None
    assert "completeness" in violations_text
    assert "uniqueness" in violations_text
    assert "row_count" in violations_text


@patch("heldtospec.output.slack.requests.post")
def test_max_violations_limit(mock_post):
    """Test that violations are truncated based on max_violations."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    # Create result with many violations
    violations = [
        {
            "metric": f"metric_{i}",
            "column": f"column_{i}",
            "value": i,
            "threshold_type": "min",
            "threshold": i + 10,
        }
        for i in range(20)
    ]

    result = MockValidationResult(passed=False, violations=violations)

    plugin = SlackOutput()
    config = {
        "webhook_url": "https://hooks.slack.com/services/T/B/X",
        "max_violations": 5,
    }

    plugin.write(result, config)

    payload = mock_post.call_args[1]["json"]

    # Find violations block
    violations_text = None
    for block in payload["blocks"]:
        if block.get("type") == "section" and "text" in block:
            text_content = block["text"].get("text", "")
            if "Violations:" in text_content:
                violations_text = text_content
                break

    assert violations_text is not None
    # Should mention "and X more violations"
    assert "more violation" in violations_text.lower()


@patch("heldtospec.output.slack.requests.post")
def test_mention_on_failure(mock_post, failure_result):
    """Test that mentions are added on failure."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    plugin = SlackOutput()
    config = {
        "webhook_url": "https://hooks.slack.com/services/T/B/X",
        "mention_on_failure": "@data-team",
    }

    plugin.write(failure_result, config)

    payload = mock_post.call_args[1]["json"]

    # Find mention block
    mention_found = False
    for block in payload["blocks"]:
        if block.get("type") == "section" and "text" in block:
            text_content = block["text"].get("text", "")
            if "@data-team" in text_content:
                mention_found = True
                break

    assert mention_found


@patch("heldtospec.output.slack.requests.post")
def test_custom_channel_and_username(mock_post, success_result):
    """Test that custom channel and username are included."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    plugin = SlackOutput()
    config = {
        "webhook_url": "https://hooks.slack.com/services/T/B/X",
        "channel": "#data-quality",
        "username": "DQ Bot",
        "icon_emoji": ":robot_face:",
    }

    plugin.write(success_result, config)

    payload = mock_post.call_args[1]["json"]

    assert payload.get("channel") == "#data-quality"
    assert payload.get("username") == "DQ Bot"
    assert payload.get("icon_emoji") == ":robot_face:"


@patch("heldtospec.output.slack.requests.post")
def test_timeout_configuration(mock_post, success_result):
    """Test that timeout can be configured."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    plugin = SlackOutput()
    config = {
        "webhook_url": "https://hooks.slack.com/services/T/B/X",
        "timeout": 60,
    }

    plugin.write(success_result, config)

    # Verify timeout was passed to requests.post
    call_kwargs = mock_post.call_args[1]
    assert call_kwargs["timeout"] == 60


@patch("heldtospec.output.slack.requests.post")
def test_network_error_doesnt_crash(mock_post, success_result, caplog):
    """Test that network errors don't crash validation."""
    mock_post.side_effect = requests.exceptions.RequestException("Network error")

    plugin = SlackOutput()
    config = {"webhook_url": "https://hooks.slack.com/services/T/B/X"}

    # Should not raise exception
    plugin.write(success_result, config)

    # Should log error
    assert "Failed to send Slack notification" in caplog.text


@patch("heldtospec.output.slack.requests.post")
def test_timeout_error_handling(mock_post, success_result, caplog):
    """Test that timeout errors are handled gracefully."""
    mock_post.side_effect = requests.exceptions.Timeout()

    plugin = SlackOutput()
    config = {"webhook_url": "https://hooks.slack.com/services/T/B/X"}

    plugin.write(success_result, config)

    # Should log specific timeout error
    assert "timed out" in caplog.text.lower()


@patch("heldtospec.output.slack.requests.post")
def test_non_200_response_logged(mock_post, success_result, caplog):
    """Test that non-200 responses are logged as warnings."""
    mock_response = Mock()
    mock_response.status_code = 400
    mock_response.text = "Invalid payload"
    mock_post.return_value = mock_response

    plugin = SlackOutput()
    config = {"webhook_url": "https://hooks.slack.com/services/T/B/X"}

    plugin.write(success_result, config)

    # Should log warning with status code
    assert "400" in caplog.text
    assert "Invalid payload" in caplog.text


def test_comparison_symbols():
    """Test that threshold comparison symbols are correct."""
    plugin = SlackOutput()

    assert plugin._get_comparison_symbol("min") == "<"
    assert plugin._get_comparison_symbol("max") == ">"
    assert plugin._get_comparison_symbol("eq") == "≠"
    assert plugin._get_comparison_symbol("equal") == "≠"
    assert plugin._get_comparison_symbol("unknown") == "vs"


@patch("heldtospec.output.slack.requests.post")
def test_summary_section_contains_key_info(mock_post, failure_result):
    """Test that summary section contains expected information."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    plugin = SlackOutput()
    config = {"webhook_url": "https://hooks.slack.com/services/T/B/X"}

    plugin.write(failure_result, config)

    payload = mock_post.call_args[1]["json"]

    # Find summary section (should be first section after header)
    summary_block = None
    for block in payload["blocks"]:
        if block.get("type") == "section" and "fields" in block:
            summary_block = block
            break

    assert summary_block is not None
    fields = summary_block["fields"]

    # Check that fields contain expected info
    fields_text = " ".join([f["text"] for f in fields])
    assert "Source:" in fields_text or "source" in fields_text.lower()
    assert "Results:" in fields_text or "result" in fields_text.lower()
    assert "Violations:" in fields_text or "violation" in fields_text.lower()
    assert "Status:" in fields_text or "status" in fields_text.lower()


@patch("heldtospec.output.slack.requests.post")
def test_footer_contains_timestamp(mock_post, success_result):
    """Test that footer contains timestamp and link."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    plugin = SlackOutput()
    config = {"webhook_url": "https://hooks.slack.com/services/T/B/X"}

    plugin.write(success_result, config)

    payload = mock_post.call_args[1]["json"]

    # Find footer (context block)
    footer_block = None
    for block in payload["blocks"]:
        if block.get("type") == "context":
            footer_block = block
            break

    assert footer_block is not None
    footer_text = footer_block["elements"][0]["text"]

    # Verify timestamp format (YYYY-MM-DD HH:MM:SS UTC)
    assert "UTC" in footer_text
    assert "Powered by HeldToSpec" in footer_text
    assert "github.com/yzm1/heldtospec" in footer_text


class TestTheViolationKeysMatchThePipeline:
    """Fourth plugin caught reading violation keys that do not exist.

    `api.py` builds exactly `{metric, column, value, threshold_type,
    threshold}`. slack.py read `metric_name`, `scope`, `actual_value` and
    `threshold_value`, so every violation line in every Slack message was::

        *Violations:*
        • unknown: N/A >

    After email.py (289) and prometheus.py (297, 298). The fixtures in this file
    had the same wrong keys, copied from what the plugin *read* rather than what
    the pipeline *emits*, which is why nineteen tests were green.
    """

    def _real_violation(self, **overrides):
        violation = {
            "metric": "column_null_percentage",
            "column": "col_a",
            "value": 12.5,
            "threshold_type": "max",
            "threshold": 5.0,
            # `None` for an ordinary threshold violation; a pluggable
            # validator's explanation otherwise. See finding 447.
            "message": None,
        }
        violation.update(overrides)
        return violation

    def _section(self, violations):
        import polars as pl

        from heldtospec.output.slack import SlackOutput

        class Result:
            passed = False
            config = None
            results = pl.DataFrame({"metric": ["m"], "value": [1.0]})

        Result.violations = violations
        return SlackOutput()._build_violations_section(Result(), {})["text"]["text"]

    def test_the_fixture_keys_match_what_api_py_constructs(self):
        """Guard: pin the fixture to the producer. Its absence is what let the
        whole file pass against a shape no run emits."""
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
        assert built == set(self._real_violation()), built

    def test_the_metric_and_column_appear(self):
        text = self._section([self._real_violation()])
        assert "column_null_percentage (col_a)" in text
        assert "unknown" not in text
        assert "N/A" not in text

    def test_the_actual_and_threshold_appear(self):
        text = self._section([self._real_violation()])
        assert "12.5" in text
        assert "5.0" in text


class TestMrkdwnEscaping:
    """A column name is user data and this is an `mrkdwn` block. Slack requires
    `&`, `<`, `>` as entities - and those three are the dangerous ones:
    `<https://evil|click here>` is link syntax and `<!everyone>` is a channel
    broadcast. Ninth untrusted-data-into-markup instance in the audit.

    Note this was only *reachable* once the key bug above was fixed: before
    that every name was replaced by the literal `unknown`, so the escaping gap
    was hidden behind a worse defect.
    """

    def _line(self, column):
        import polars as pl

        from heldtospec.output.slack import SlackOutput

        class Result:
            passed = False
            config = None
            results = pl.DataFrame({"metric": ["m"], "value": [1.0]})
            violations = [
                {
                    "metric": "m",
                    "column": column,
                    "value": 1.0,
                    "threshold_type": "max",
                    "threshold": 0.0,
                }
            ]

        text = SlackOutput()._build_violations_section(Result(), {})["text"]["text"]
        return text.splitlines()[-1]

    def test_link_syntax_is_neutralised(self):
        line = self._line("<https://evil.example.com|click here>")
        assert "<https://evil.example.com|click here>" not in line
        assert "&lt;https://evil.example.com|click here&gt;" in line

    def test_a_channel_broadcast_is_neutralised(self):
        line = self._line("<!everyone>")
        assert "<!everyone>" not in line
        assert "&lt;!everyone&gt;" in line

    def test_an_ampersand_becomes_an_entity(self):
        assert "a &amp; b" in self._line("a & b")

    def test_an_ordinary_name_is_untouched(self):
        assert "(customer_id)" in self._line("customer_id")

    def test_bold_markers_still_style_and_that_is_documented(self):
        """mrkdwn has no escape for `*`/`_`, so this is cosmetic and stated in
        the helper's docstring rather than silently ignored."""
        from heldtospec.output.slack import _mrkdwn

        assert _mrkdwn("*bold*") == "*bold*"
        # Whitespace-normalised: the phrase wraps across a line in the
        # docstring, so a raw substring check failed on the newline.
        prose = " ".join(_mrkdwn.__doc__.split())
        assert "Slack offers no mechanism" in prose


class TestTheWebhookTokenNeverReachesTheLog:
    SECRET = "https://hooks.slack.com/services/T00/B00/XXXXsecretTOKEN"

    def test_a_gov_slack_host_is_masked_too(self):
        """The `hooks.slack.com` substring check missed GovSlack, and the
        fallback was `_mask_credentials`, a no-op for path-borne secrets."""
        from heldtospec.output.slack import _mask_webhook_url

        url = "https://hooks.slack-gov.com/services/T0/B0/XXXXsecretTOKEN"
        assert "XXXXsecretTOKEN" not in _mask_webhook_url(url)

    def test_a_host_that_only_mentions_slack_keeps_its_own_name(self):
        """The special case once matched `hooks.slack.com` anywhere in the
        URL, so a relay was logged as if it were Slack."""
        from heldtospec.output.slack import _mask_webhook_url

        for url in (
            "https://relay.example/hooks.slack.com/XXXXsecretTOKEN",
            "https://relay.example/?next=hooks.slack.com",
            "https://hooks.slack.com.relay.example/services/XXXXsecretTOKEN",
        ):
            masked = _mask_webhook_url(url)
            assert masked.startswith("https://") and "XXXXsecretTOKEN" not in masked
            assert masked != "https://hooks.slack.com/services/***", url

    def test_the_slack_host_is_recognised_in_any_case(self):
        from heldtospec.output.slack import _mask_webhook_url

        url = "https://HOOKS.Slack.com/services/T0/B0/XXXXsecretTOKEN"
        assert _mask_webhook_url(url) == "https://hooks.slack.com/services/***"

    def test_an_unparseable_url_is_still_masked(self):
        from heldtospec.output.slack import _mask_webhook_url

        masked = _mask_webhook_url("https://[hooks.slack.com/XXXXsecretTOKEN")
        assert "XXXXsecretTOKEN" not in masked

    def test_an_arbitrary_relay_host_is_masked(self):
        from heldtospec.output.slack import _mask_webhook_url

        url = "https://relay.internal/slack/XXXXsecretTOKEN"
        assert "XXXXsecretTOKEN" not in _mask_webhook_url(url)

    def test_mask_credentials_alone_would_not_have_helped(self):
        """Why `_redact_url` is a separate function - IC-79."""
        from heldtospec.errors import _mask_credentials

        assert _mask_credentials(self.SECRET) == self.SECRET

    def test_a_request_failure_does_not_log_the_token(self, caplog):
        import logging
        import unittest.mock as mock

        import polars as pl
        import requests

        import heldtospec.output.slack as slack_module

        class Result:
            passed = False
            config = None
            results = pl.DataFrame({"metric": ["m"], "value": [1.0]})
            violations = []

        def boom(url, **kwargs):
            raise requests.exceptions.ConnectionError(
                f"Max retries exceeded with url: {url}"
            )

        with mock.patch.object(slack_module.requests, "post", boom):
            with caplog.at_level(logging.ERROR):
                slack_module.SlackOutput().write(Result(), {"webhook_url": self.SECRET})

        messages = " ".join(record.getMessage() for record in caplog.records)
        assert messages, "the failure was not logged"
        assert "XXXXsecretTOKEN" not in messages, messages


class TestTheUserAgentIsDerived:
    def test_it_matches_the_package_version(self):
        import inspect

        from heldtospec import __version__
        from heldtospec.output.slack import SlackOutput

        source = inspect.getsource(SlackOutput._send_webhook)
        code = "\n".join(
            line for line in source.splitlines() if not line.lstrip().startswith("#")
        )
        assert "__version__" in code
        assert f'"HeldToSpec/{__version__}"' not in code, "still a literal"
