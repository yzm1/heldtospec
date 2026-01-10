"""Unit tests for Slack webhook output plugin."""

import json
from unittest.mock import MagicMock, Mock, patch

import polars as pl
import pytest
import requests

from quivra.output.registry import output_registry
from quivra.output.slack import SlackOutput, _mask_webhook_url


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
    """Validation result with violations."""
    df = pl.DataFrame(
        {
            "metric": ["row_count", "completeness", "uniqueness"],
            "value": [450.0, 0.85, 0.98],  # All floats to avoid mixed types
            "column": [None, "customer_id", "order_id"],
        }
    )
    violations = [
        {
            "metric_name": "completeness",
            "scope": "orders.customer_id",
            "actual_value": 0.85,
            "threshold_type": "min",
            "threshold_value": 0.95,
        },
        {
            "metric_name": "uniqueness",
            "scope": "orders.order_id",
            "actual_value": 0.98,
            "threshold_type": "min",
            "threshold_value": 1.0,
        },
        {
            "metric_name": "row_count",
            "scope": "orders",
            "actual_value": 450,
            "threshold_type": "min",
            "threshold_value": 500,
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


@patch("quivra.output.slack.requests.post")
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


@patch("quivra.output.slack.requests.post")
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


@patch("quivra.output.slack.requests.post")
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


@patch("quivra.output.slack.requests.post")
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


@patch("quivra.output.slack.requests.post")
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


@patch("quivra.output.slack.requests.post")
def test_max_violations_limit(mock_post):
    """Test that violations are truncated based on max_violations."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    # Create result with many violations
    violations = [
        {
            "metric_name": f"metric_{i}",
            "scope": f"scope_{i}",
            "actual_value": i,
            "threshold_type": "min",
            "threshold_value": i + 10,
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


@patch("quivra.output.slack.requests.post")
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


@patch("quivra.output.slack.requests.post")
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


@patch("quivra.output.slack.requests.post")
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


@patch("quivra.output.slack.requests.post")
def test_network_error_doesnt_crash(mock_post, success_result, caplog):
    """Test that network errors don't crash validation."""
    mock_post.side_effect = requests.exceptions.RequestException("Network error")

    plugin = SlackOutput()
    config = {"webhook_url": "https://hooks.slack.com/services/T/B/X"}

    # Should not raise exception
    plugin.write(success_result, config)

    # Should log error
    assert "Failed to send Slack notification" in caplog.text


@patch("quivra.output.slack.requests.post")
def test_timeout_error_handling(mock_post, success_result, caplog):
    """Test that timeout errors are handled gracefully."""
    mock_post.side_effect = requests.exceptions.Timeout()

    plugin = SlackOutput()
    config = {"webhook_url": "https://hooks.slack.com/services/T/B/X"}

    plugin.write(success_result, config)

    # Should log specific timeout error
    assert "timed out" in caplog.text.lower()


@patch("quivra.output.slack.requests.post")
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


@patch("quivra.output.slack.requests.post")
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


@patch("quivra.output.slack.requests.post")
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
    assert "Powered by Quivra" in footer_text
    assert "github.com/yzm1/quivra" in footer_text
