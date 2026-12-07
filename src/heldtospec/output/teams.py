"""Microsoft Teams webhook output plugin for sending validation results to Teams channels."""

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
    """Mask Teams webhook URL for safe logging."""
    # Both forms are live: the classic outlook.office.com/webhook/... and the
    # newer <tenant>.webhook.office.com/webhookb2/.... Only the latter was
    # covered, so a classic Teams webhook - which IS the credential - was
    # logged in full. The parsed host is compared, not a substring, so a relay
    # URL that only mentions office.com in its path keeps its real host.
    host = _host(url)
    if host == "outlook.office.com" or host.endswith(".webhook.office.com"):
        return "https://***.office.com/webhook/***"
    # The fallback was `_mask_credentials`, which is a no-op for this shape: it
    # masks `user:pass@host` and `key=value`, and a webhook's secret is a path
    # segment. Any relay or proxy host therefore leaked the token in full.
    return _redact_url(url)


def _host(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def _card_text(text: object) -> str:
    """Escape user data for an Adaptive Card ``TextBlock``.

    A TextBlock renders a markdown subset, and the construct that matters is
    ``[text](url)`` - a clickable link. A column name of
    ``[click here](https://evil.example.com)`` would put one into a message a
    whole channel reads. Emphasis markers are escaped alongside it.

    Only the link-forming characters are escaped, deliberately. Emphasis
    markers are left alone: **every** metric name contains an underscore
    (`column_null_percentage`), so escaping `_` would put a backslash into
    every line of every card - and if Teams did not honour the escape the user
    would see them. That is a certain cost against a cosmetic risk. A column
    name rendering in italics is untidy; a column name becoming a clickable
    link is not.

    Backslash escaping, per CommonMark, which is what Teams' markdown parser
    implements. Not verified against a live Teams tenant - what is verified
    here is that the metacharacters no longer form a link pattern.
    """
    out = str(text).replace("\\", "\\\\")
    for char in ("[", "]"):
        out = out.replace(char, "\\" + char)
    return out


@register_output("teams")
class TeamsOutput(OutputTarget):
    """
    Send validation results to Microsoft Teams via incoming webhook.

    Microsoft Teams uses the Adaptive Cards format for rich messaging.

    Config options:
        webhook_url: Teams webhook URL (required, supports env vars like ${TEAMS_WEBHOOK_URL})
        title: Custom message title (optional, overrides default)
        notify_on_success: Send notification on successful validation (default: True)
        notify_on_failure: Send notification on validation failure (default: True)
        mention_on_failure: Mention user/group on failure (optional, e.g., "<at>data-team</at>")
        include_summary: Include metrics summary in message (default: True)
        include_violations: Include violation details in message (default: True)
        max_violations: Maximum number of violations to show (default: 10)
        timeout: HTTP request timeout in seconds (default: 30)
        theme_color: Card accent color (default: auto based on status - green/red)

    Example:
        outputs:
          - type: teams
            webhook_url: "${TEAMS_WEBHOOK_URL}"
            notify_on_success: false
            mention_on_failure: "<at>Data Team</at>"
            max_violations: 5
    """

    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        """Send validation results to Teams via webhook."""
        # Bound before the try so the handler can redact with it even when
        # `_get_webhook_url` is what raised.
        webhook_url = ""
        try:
            # 1. Validate configuration
            webhook_url = self._get_webhook_url(config)

            # 2. Check notification conditions
            if not self._should_notify(result, config):
                logger.debug("Skipping Teams notification based on config")
                return

            # 3. Build message payload (Adaptive Card format)
            payload = self._build_message(result, config)

            # 4. Send to Teams
            self._send_webhook(webhook_url, payload, config)

        except Exception as e:
            # Output failures shouldn't break validation. Redacted because
            # this catches everything, including exceptions whose text embeds
            # the webhook URL -- this path had no redaction at all.
            logger.error(
                "Failed to send Teams notification: %s",
                redact_url_in_message(str(e), webhook_url),
            )

    def _get_webhook_url(self, config: dict[str, Any]) -> str:
        """Extract and validate webhook URL from config."""
        webhook_url = config.get("webhook_url")
        if not webhook_url:
            raise ValueError("Teams output requires 'webhook_url' in config")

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
        """Build Teams Adaptive Card message from validation results."""
        # Determine theme color based on result
        theme_color = config.get("theme_color")
        if not theme_color:
            theme_color = "00FF00" if result.passed else "FF0000"  # Green or Red

        # Remove # if present
        if theme_color.startswith("#"):
            theme_color = theme_color[1:]

        # Build card body sections
        body = []

        # Title with status
        title_text = config.get("title") or self._get_title_text(result)
        body.append(
            {
                "type": "TextBlock",
                "text": title_text,
                "weight": "Bolder",
                "size": "Large",
                "wrap": True,
            }
        )

        notice = sampling_notice(result)
        if notice:
            # A caveat on the verdict, so it does not hide behind
            # `include_summary`.
            body.append(
                {
                    "type": "TextBlock",
                    "text": f"⚠️ {_card_text(notice)}",
                    "wrap": True,
                }
            )

        # Summary section
        if config.get("include_summary", True):
            body.extend(self._build_summary_section(result, config))

        # Violations section (only if validation failed)
        if not result.passed and config.get("include_violations", True):
            violations_items = self._build_violations_section(result, config)
            if violations_items:
                body.append({"type": "TextBlock", "text": "", "separator": True})
                body.extend(violations_items)

        # Mention on failure
        if not result.passed:
            mention = config.get("mention_on_failure")
            if mention:
                body.append(
                    {
                        "type": "TextBlock",
                        "text": f"{mention} please investigate",
                        "weight": "Bolder",
                        "wrap": True,
                        "separator": True,
                    }
                )

        # Footer with timestamp
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        body.append(
            {
                "type": "TextBlock",
                "text": f"⏰ {timestamp}",
                "size": "Small",
                "isSubtle": True,
                "separator": True,
            }
        )

        # Build Adaptive Card
        adaptive_card = {
            "type": "AdaptiveCard",
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.2",
            "body": body,
        }

        # Wrap in message card format for Teams
        message_card = {
            "type": "message",
            "attachments": [
                {
                    "contentType": "application/vnd.microsoft.card.adaptive",
                    "contentUrl": None,
                    "content": adaptive_card,
                }
            ],
        }

        # Add theme color as summary (legacy support)
        message_card["summary"] = title_text
        message_card["themeColor"] = theme_color

        return message_card

    def _get_title_text(self, result: Any) -> str:
        """Generate title text with appropriate emoji."""
        if result.passed:
            return "✅ Data Quality Check Passed"
        else:
            return "❌ Data Quality Check Failed"

    def _build_summary_section(
        self, result: Any, config: dict[str, Any]
    ) -> list[dict[str, Any]]:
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

        facts: list[dict[str, Any]] = [
            {
                "type": "FactSet",
                "facts": [
                    {"title": "Source", "value": config_name},
                    {
                        "title": "Results",
                        "value": f"{total_results} metric{'s' if total_results != 1 else ''} evaluated",
                    },
                ],
            }
        ]

        if not result.passed:
            facts[0]["facts"].append(
                {
                    "title": "Violations",
                    "value": f"{violations_count} threshold{'s' if violations_count != 1 else ''} breached",
                }
            )

        facts[0]["facts"].append({"title": "Status", "value": status_text})

        return facts

    def _build_violations_section(
        self, result: Any, config: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Build violations section with detailed failure information."""
        if not result.violations:
            return []

        max_violations = config.get("max_violations", 10)
        violations = result.violations[:max_violations]

        items = []

        # Header
        items.append(
            {
                "type": "TextBlock",
                "text": "**Violations:**",
                "weight": "Bolder",
                "wrap": True,
            }
        )

        # Build violation list
        violation_lines = []
        for v in violations:
            # Format: metric_name (scope): actual vs threshold
            # The keys `api.py` actually builds: metric, column, value,
            # threshold_type, threshold. This read `metric_name`, `scope`,
            # `actual_value` and `threshold_value` - four names that never
            # exist - so every violation line in every Teams card read
            #
            #   • unknown: N/A >
            #
            # Fifth plugin with this defect, after email.py, prometheus.py
            # (twice) and slack.py. Escaped, because a column name is user data
            # and a TextBlock renders markdown.
            metric_name = _card_text(v.get("metric", "unknown"))
            scope = _card_text(v.get("column") or "")
            actual = _card_text(v.get("value", "N/A"))
            threshold_type = v.get("threshold_type", "")
            threshold_value = _card_text(v.get("threshold", ""))

            # Build violation description
            desc = f"• {metric_name} ({scope})" if scope else f"• {metric_name}"

            # Add comparison
            if threshold_type and v.get("threshold") is not None:
                symbol = _card_text(self._get_comparison_symbol(threshold_type))
                desc += f": {actual} {symbol} {threshold_value}"

            # A pluggable validator's own explanation. Without it a failure over
            # a non-numeric value read as the value, the validator's name and
            # the value again - `_get_comparison_symbol` falls back to "vs" for
            # a name it does not know, which is the only honest thing it can do
            # with one, but it says nothing about what went wrong.
            message = v.get("message")
            if message:
                desc += f" — {_card_text(str(message))}"

            violation_lines.append(desc)

        # Add violations as single text block
        items.append(
            {"type": "TextBlock", "text": "\n".join(violation_lines), "wrap": True}
        )

        # Add truncation notice if needed
        total_violations = len(result.violations)
        if total_violations > max_violations:
            remaining = total_violations - max_violations
            items.append(
                {
                    "type": "TextBlock",
                    "text": f"_... and {remaining} more violation{'s' if remaining != 1 else ''}_",
                    "isSubtle": True,
                    "wrap": True,
                }
            )

        return items

    def _get_comparison_symbol(self, threshold_type: str) -> str:
        """Get comparison symbol for threshold type."""
        symbols = {
            "min": "<",
            "max": ">",
            "eq": "≠",
            "equal": "≠",
        }
        return symbols.get(threshold_type, "vs")

    def _send_webhook(
        self, webhook_url: str, payload: dict[str, Any], config: dict[str, Any]
    ) -> None:
        """Send HTTP POST to Teams webhook."""
        timeout = config.get("timeout", 30)
        masked_url = _mask_webhook_url(webhook_url)

        try:
            logger.debug(f"Sending Teams notification to {masked_url}")

            response = requests.post(
                webhook_url,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    # Derived: a hardcoded literal would drift at the next
                    # release, and it was the second one in src/.
                    "User-Agent": f"HeldToSpec/{__version__}",
                },
                timeout=timeout,
            )

            if response.status_code == 200:
                logger.info("✓ Teams notification sent successfully")
            elif response.status_code == 429:
                logger.warning("Teams webhook rate limited, notification delayed")
            else:
                logger.warning(
                    f"Teams webhook returned status {response.status_code}: {response.text[:200]}"
                )

        except requests.exceptions.Timeout:
            logger.error(f"Teams webhook request timed out after {timeout}s")
        except requests.exceptions.RequestException as e:
            # `masked_url` was computed above and used only for the DEBUG line,
            # while a requests exception embeds the URL it failed on - so the
            # ERROR line, the one visible at default level, carried the token.
            logger.error(
                "Failed to send Teams notification: %s",
                redact_url_in_message(str(e), webhook_url),
            )
        except Exception as e:
            logger.error(
                "Unexpected error sending Teams notification: %s",
                redact_url_in_message(str(e), webhook_url),
            )
