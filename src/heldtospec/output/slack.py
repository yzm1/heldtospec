"""Slack webhook output plugin for sending validation results to Slack channels."""

import logging
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import requests

from .. import __version__
from ..api import ValidationResult
from ..errors import _redact_url, redact_url_in_message
from .base import OutputTarget
from .processing import sampling_notice
from .registry import register_output

logger = logging.getLogger(__name__)


def _mask_webhook_url(url: str) -> str:
    """Mask a Slack webhook URL for safe logging.

    The fallback used to be `_mask_credentials`, which is a **no-op** for this
    shape - it masks `user:pass@host` and `key=value`, and a webhook's secret is
    a path segment:

        _mask_credentials("https://hooks.slack.com/services/T0/B0/tok")
          -> unchanged

    The `hooks.slack.com` special case covered the common URL, but not
    `hooks.slack-gov.com` (GovSlack) and not a relay or proxy, both of which
    fell through to the no-op with the token intact. `_redact_url` keeps scheme
    and host and drops the rest, so it is safe for any host.

    The special case compares the parsed host, not a substring: a relay URL
    that merely mentions `hooks.slack.com` in its path or query is not Slack,
    and the log line should name the host it really went to.
    """
    if _host(url) == "hooks.slack.com":
        return "https://hooks.slack.com/services/***"
    return _redact_url(url)


def _host(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def _mrkdwn(text: object) -> str:
    """Escape user data for a Slack `mrkdwn` block.

    Slack requires `&`, `<` and `>` encoded as entities, and those three are
    exactly the dangerous ones: `<https://evil|click here>` is link syntax and
    `<!everyone>` is a channel broadcast, so an unescaped column name could put
    either into a message.

    `*bold*` and `_italic_` are not escapable in mrkdwn - Slack offers no
    mechanism - so data containing them will still style. That is cosmetic;
    links and broadcasts are not.
    """
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@register_output("slack")
class SlackOutput(OutputTarget):
    """
    Send validation results to Slack via incoming webhook.

    Config options:
        webhook_url: Slack webhook URL (required, supports env vars like ${SLACK_WEBHOOK_URL})
        channel: Override webhook's default channel (optional, e.g., "#data-quality")
        username: Custom bot name (optional, default: "HeldToSpec")
        icon_emoji: Bot icon emoji (optional, e.g., ":chart_with_upwards_trend:")
        notify_on_success: Send notification on successful validation (default: True)
        notify_on_failure: Send notification on validation failure (default: True)
        mention_on_failure: Mention user/group on failure (optional, e.g., "@data-team")
        include_summary: Include metrics summary in message (default: True)
        include_violations: Include violation details in message (default: True)
        max_violations: Maximum number of violations to show (default: 10)
        timeout: HTTP request timeout in seconds (default: 30)

    Example:
        outputs:
          - type: slack
            webhook_url: "${SLACK_WEBHOOK_URL}"
            notify_on_success: false
            mention_on_failure: "@data-team"
            max_violations: 5
    """

    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        """Send validation results to Slack via webhook."""
        # Bound before the try so the handler can redact with it even when
        # `_get_webhook_url` is what raised.
        webhook_url = ""
        try:
            # 1. Validate configuration
            webhook_url = self._get_webhook_url(config)

            # 2. Check notification conditions
            if not self._should_notify(result, config):
                logger.debug("Skipping Slack notification based on config")
                return

            # 3. Build message payload
            payload = self._build_message(result, config)

            # 4. Send to Slack
            self._send_webhook(webhook_url, payload, config)

        except Exception as e:
            # Output failures shouldn't break validation. Masked because this
            # catches everything, including exceptions whose text embeds the
            # webhook URL.
            logger.error(
                "Failed to send Slack notification: %s",
                redact_url_in_message(str(e), webhook_url),
            )

    def _get_webhook_url(self, config: dict[str, Any]) -> str:
        """Extract and validate webhook URL from config."""
        webhook_url = config.get("webhook_url")
        if not webhook_url:
            raise ValueError("Slack output requires 'webhook_url' in config")

        if not isinstance(webhook_url, str):
            raise ValueError(f"webhook_url must be a string, got {type(webhook_url)}")

        if not webhook_url.startswith("https://"):
            raise ValueError("webhook_url must use HTTPS")

        return webhook_url

    def _should_notify(self, result: ValidationResult, config: dict[str, Any]) -> bool:
        """Determine if notification should be sent based on config and result."""
        notify_on_success = config.get("notify_on_success", True)
        notify_on_failure = config.get("notify_on_failure", True)

        if result.passed:
            return bool(notify_on_success)
        else:
            return bool(notify_on_failure)

    def _build_message(self, result: Any, config: dict[str, Any]) -> dict[str, Any]:
        """Build Slack Block Kit message from validation results."""
        # Annotated: inferred from the first append, mypy narrowed the element
        # type to the header block's shape and rejected the context block below.
        blocks: list[dict[str, Any]] = []

        # Header block with status emoji
        header_text = self._get_header_text(result)
        blocks.append(
            {
                "type": "header",
                "text": {"type": "plain_text", "text": header_text, "emoji": True},
            }
        )

        notice = sampling_notice(result)
        if notice:
            # Always shown, regardless of `include_summary`: this is a caveat on
            # the verdict itself, not a detail of it.
            blocks.append(
                {
                    "type": "context",
                    "elements": [
                        {"type": "mrkdwn", "text": f":warning: {_mrkdwn(notice)}"}
                    ],
                }
            )

        # Summary section
        if config.get("include_summary", True):
            blocks.append(self._build_summary_section(result, config))

        # Violations section (only if validation failed)
        if not result.passed and config.get("include_violations", True):
            violations_block = self._build_violations_section(result, config)
            if violations_block:
                blocks.append({"type": "divider"})
                blocks.append(violations_block)

        # Mention on failure
        if not result.passed:
            mention = config.get("mention_on_failure")
            if mention:
                blocks.append(
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"{mention} please investigate",
                        },
                    }
                )

        # Footer with timestamp
        blocks.append({"type": "divider"})
        blocks.append(self._build_footer_section())

        # Build final payload
        payload: dict[str, Any] = {"blocks": blocks}

        # Optional overrides
        if channel := config.get("channel"):
            payload["channel"] = channel
        if username := config.get("username"):
            payload["username"] = username
        if icon_emoji := config.get("icon_emoji"):
            payload["icon_emoji"] = icon_emoji

        return payload

    def _get_header_text(self, result: Any) -> str:
        """Generate header text with appropriate emoji."""
        if result.passed:
            return "✅ Data Quality Check Passed"
        else:
            return "❌ Data Quality Check Failed"

    def _build_summary_section(
        self, result: Any, config: dict[str, Any]
    ) -> dict[str, Any]:
        """Build summary section with key metrics."""
        total_results = len(result.results)
        violations_count = len(result.violations)
        status_text = "All checks passed" if result.passed else "⚠️ Action required"

        # Try to get config source info
        config_name = "unknown"
        if result.config and hasattr(result.config, "name"):
            config_name = result.config.name or "config.yaml"
        elif result.config:
            config_name = "config.yaml"

        fields = [
            {"type": "mrkdwn", "text": f"*Source:*\n{config_name}"},
            {
                "type": "mrkdwn",
                "text": f"*Results:*\n{total_results} metric{'s' if total_results != 1 else ''} evaluated",
            },
        ]

        if not result.passed:
            fields.append(
                {
                    "type": "mrkdwn",
                    "text": f"*Violations:*\n{violations_count} threshold{'s' if violations_count != 1 else ''} breached",
                }
            )

        fields.append({"type": "mrkdwn", "text": f"*Status:*\n{status_text}"})

        return {"type": "section", "fields": fields}

    def _build_violations_section(
        self, result: Any, config: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Build violations section with detailed failure information."""
        if not result.violations:
            return None

        max_violations = config.get("max_violations", 10)
        violations = result.violations[:max_violations]

        violation_lines = ["*Violations:*"]
        for v in violations:
            # Format: metric_name (scope): actual vs threshold
            # The keys `api.py` actually builds: metric, column, value,
            # threshold_type, threshold. This read `metric_name`, `scope`,
            # `actual_value` and `threshold_value` - four names that never
            # exist - so every violation line in every Slack message read
            #
            #   *Violations:*
            #   • unknown: N/A >
            #
            # Fourth plugin with this defect, after email.py and prometheus.py
            # (twice). Escaped, because a column name is user data and this is
            # an mrkdwn block.
            metric_name = _mrkdwn(v.get("metric", "unknown"))
            scope = _mrkdwn(v.get("column") or "")
            actual = _mrkdwn(v.get("value", "N/A"))
            threshold_type = v.get("threshold_type", "")
            threshold_value = _mrkdwn(v.get("threshold", ""))

            # Build violation description
            desc = f"• {metric_name} ({scope})" if scope else f"• {metric_name}"

            # Add comparison
            if threshold_type and v.get("threshold") is not None:
                symbol = _mrkdwn(self._get_comparison_symbol(threshold_type))
                desc += f": {actual} {symbol} {threshold_value}"

            # A pluggable validator's own explanation. Without it a failure over
            # a non-numeric value read as the value, the validator's name and
            # the value again - `_get_comparison_symbol` falls back to "vs" for
            # a name it does not know, which is the only honest thing it can do
            # with one, but it says nothing about what went wrong.
            message = v.get("message")
            if message:
                desc += f" — {_mrkdwn(str(message))}"

            violation_lines.append(desc)

        # Add truncation notice if needed
        total_violations = len(result.violations)
        if total_violations > max_violations:
            remaining = total_violations - max_violations
            violation_lines.append(
                f"_... and {remaining} more violation{'s' if remaining != 1 else ''}_"
            )

        text = "\n".join(violation_lines)
        return {"type": "section", "text": {"type": "mrkdwn", "text": text}}

    def _get_comparison_symbol(self, threshold_type: str) -> str:
        """Get comparison symbol for threshold type."""
        symbols = {
            "min": "<",
            "max": ">",
            "eq": "≠",
            "equal": "≠",
        }
        return symbols.get(threshold_type, "vs")

    def _build_footer_section(self) -> dict[str, Any]:
        """Build footer with timestamp and link."""
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        footer_text = (
            f"⏰ {timestamp} • "
            f"Powered by HeldToSpec • "
            f"<https://github.com/yzm1/heldtospec|View on GitHub>"
        )

        return {
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": footer_text}],
        }

    def _send_webhook(
        self, webhook_url: str, payload: dict[str, Any], config: dict[str, Any]
    ) -> None:
        """Send HTTP POST to Slack webhook."""
        timeout = config.get("timeout", 30)
        masked_url = _mask_webhook_url(webhook_url)

        try:
            logger.debug(f"Sending Slack notification to {masked_url}")

            response = requests.post(
                webhook_url,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    # Derived: a second hardcoded version literal would drift
                    # at the next release, and cli/main.py already carries a
                    # comment claiming it was "the only hardcoded version
                    # string in src/" - which this one made false.
                    "User-Agent": f"HeldToSpec/{__version__}",
                },
                timeout=timeout,
            )

            if response.status_code == 200:
                logger.info("✓ Slack notification sent successfully")
            else:
                logger.warning(
                    f"Slack webhook returned status {response.status_code}: {response.text}"
                )

        except requests.exceptions.Timeout:
            logger.error(f"Slack webhook request timed out after {timeout}s")
        except requests.exceptions.RequestException as e:
            # `masked_url` was computed three lines above and used only for the
            # debug line. A requests exception embeds the URL it failed on, so
            # the ERROR line - the one visible at default log level - carried
            # the token:
            #
            #   Failed to send Slack notification: HTTPSConnectionPool: Max
            #   retries exceeded with url: https://hooks.slack.com/services/T0/B0/XXXXsecretTOKEN
            logger.error(
                "Failed to send Slack notification: %s",
                redact_url_in_message(str(e), webhook_url),
            )
        except Exception as e:
            logger.error(
                "Unexpected error sending Slack notification: %s",
                redact_url_in_message(str(e), webhook_url),
            )
