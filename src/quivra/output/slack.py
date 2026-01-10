"""Slack webhook output plugin for sending validation results to Slack channels."""

import json
import logging
from datetime import datetime, timezone
from typing import Any

import requests

from .base import OutputTarget
from .registry import register_output
from ..errors import _mask_credentials

logger = logging.getLogger(__name__)


def _mask_webhook_url(url: str) -> str:
    """Mask Slack webhook URL for safe logging."""
    if "hooks.slack.com" in url:
        return "https://hooks.slack.com/services/***"
    return _mask_credentials(url)


@register_output("slack")
class SlackOutput(OutputTarget):
    """
    Send validation results to Slack via incoming webhook.

    Config options:
        webhook_url: Slack webhook URL (required, supports env vars like ${SLACK_WEBHOOK_URL})
        channel: Override webhook's default channel (optional, e.g., "#data-quality")
        username: Custom bot name (optional, default: "Quivra")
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

    def write(self, result: Any, config: dict[str, Any]) -> None:
        """Send validation results to Slack via webhook."""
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
            # Output failures shouldn't break validation
            logger.error(f"Failed to send Slack notification: {e}")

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

    def _should_notify(self, result: Any, config: dict[str, Any]) -> bool:
        """Determine if notification should be sent based on config and result."""
        notify_on_success = config.get("notify_on_success", True)
        notify_on_failure = config.get("notify_on_failure", True)

        if result.passed:
            return notify_on_success
        else:
            return notify_on_failure

    def _build_message(self, result: Any, config: dict[str, Any]) -> dict[str, Any]:
        """Build Slack Block Kit message from validation results."""
        blocks = []

        # Header block with status emoji
        header_text = self._get_header_text(result)
        blocks.append(
            {
                "type": "header",
                "text": {"type": "plain_text", "text": header_text, "emoji": True},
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
        status_text = (
            "All checks passed" if result.passed else "⚠️ Action required"
        )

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
            metric_name = v.get("metric_name", "unknown")
            scope = v.get("scope", "")
            actual = v.get("actual_value", "N/A")
            threshold_type = v.get("threshold_type", "")
            threshold_value = v.get("threshold_value", "")

            # Build violation description
            if scope:
                desc = f"• {metric_name} ({scope})"
            else:
                desc = f"• {metric_name}"

            # Add comparison
            if threshold_type and threshold_value is not None:
                desc += f": {actual} {self._get_comparison_symbol(threshold_type)} {threshold_value}"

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
            f"Powered by Quivra • "
            f"<https://github.com/yzm1/quivra|View on GitHub>"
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
                    "User-Agent": "Quivra/0.3.0",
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
            logger.error(f"Failed to send Slack notification: {e}")
        except Exception as e:
            logger.error(f"Unexpected error sending Slack notification: {e}")
