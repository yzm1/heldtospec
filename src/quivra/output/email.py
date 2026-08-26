"""Email notification output plugin for sending validation results via email."""

import html
import logging
import smtplib
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from ..api import ValidationResult
from ..errors import _mask_credentials
from .base import OutputTarget
from .processing import sampling_notice
from .registry import register_output

logger = logging.getLogger(__name__)


def _mask_email(email: str) -> str:
    """Mask email address for safe logging."""
    if "@" in email:
        local, domain = email.split("@", 1)
        return f"{local[:2]}***@{domain}"
    return email


@register_output("email")
class EmailOutput(OutputTarget):
    """
    Send validation results via email using SMTP.

    Supports both plain text and HTML email formats.

    Config options:
        smtp_host: SMTP server hostname (required)
        smtp_port: SMTP server port (default: 587 for TLS, 25 for no TLS)
        smtp_username: SMTP authentication username (optional, supports env vars)
        smtp_password: SMTP authentication password (optional, supports env vars)
        use_tls: Enable TLS encryption (default: True)
        use_ssl: Use SSL instead of TLS (default: False, port 465 required)
        from_address: Sender email address (required)
        to_addresses: List of recipient email addresses (required)
        cc_addresses: List of CC recipient email addresses (optional)
        subject: Email subject (optional, default based on validation status)
        notify_on_success: Send notification on successful validation (default: True)
        notify_on_failure: Send notification on validation failure (default: True)
        include_summary: Include metrics summary in email (default: True)
        include_violations: Include violation details in email (default: True)
        max_violations: Maximum number of violations to show (default: 10)
        html_format: Send HTML formatted email (default: True)
        timeout: SMTP connection timeout in seconds (default: 30)

    Example:
        outputs:
          - type: email
            smtp_host: smtp.gmail.com
            smtp_port: 587
            use_tls: true
            smtp_username: "${EMAIL_USER}"
            smtp_password: "${EMAIL_PASSWORD}"
            from_address: "alerts@example.com"
            to_addresses:
              - "data-team@example.com"
              - "alerts@example.com"
            cc_addresses:
              - "manager@example.com"
            subject: "[Quivra] Data Quality Alert"
            notify_on_success: false
            max_violations: 5
    """

    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        """Send validation results via email."""
        try:
            # 1. Validate configuration
            smtp_config = self._validate_config(config)

            # 2. Check notification conditions
            if not self._should_notify(result, config):
                logger.debug("Skipping email notification based on config")
                return

            # 3. Build email message
            message = self._build_message(result, config, smtp_config)

            # 4. Send email
            self._send_email(message, smtp_config, config)

        except Exception as e:
            # Output failures shouldn't break validation.
            #
            # Masked: this logs arbitrary exception text, and `_mask_credentials`
            # was imported at the top of this module and never called - while
            # both of its siblings, `slack.py` and `teams.py`, import *and* call
            # it. It handles `password=...` as well as URL-style credentials.
            logger.error(
                f"Failed to send email notification: {_mask_credentials(str(e))}"
            )

    def _validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """Extract and validate SMTP configuration."""
        smtp_host = config.get("smtp_host")
        if not smtp_host:
            raise ValueError("Email output requires 'smtp_host' in config")

        from_address = config.get("from_address")
        if not from_address:
            raise ValueError("Email output requires 'from_address' in config")

        to_addresses = config.get("to_addresses")
        if not to_addresses or not isinstance(to_addresses, list):
            raise ValueError("Email output requires 'to_addresses' as a list in config")

        # Determine default port based on TLS/SSL settings
        use_tls = config.get("use_tls", True)
        use_ssl = config.get("use_ssl", False)
        default_port = 465 if use_ssl else (587 if use_tls else 25)
        smtp_port = config.get("smtp_port", default_port)

        return {
            "smtp_host": smtp_host,
            "smtp_port": smtp_port,
            "smtp_username": config.get("smtp_username"),
            "smtp_password": config.get("smtp_password"),
            "use_tls": use_tls,
            "use_ssl": use_ssl,
            "from_address": from_address,
            "to_addresses": to_addresses,
            "cc_addresses": config.get("cc_addresses", []),
        }

    def _should_notify(self, result: ValidationResult, config: dict[str, Any]) -> bool:
        """Determine if notification should be sent based on config and result."""
        notify_on_success = config.get("notify_on_success", True)
        notify_on_failure = config.get("notify_on_failure", True)

        if result.passed:
            return bool(notify_on_success)
        else:
            return bool(notify_on_failure)

    def _build_message(
        self, result: Any, config: dict[str, Any], smtp_config: dict[str, Any]
    ) -> MIMEMultipart:
        """Build email message with plain text and optional HTML."""
        # Create message container
        message = MIMEMultipart("alternative")
        message["From"] = smtp_config["from_address"]
        message["To"] = ", ".join(smtp_config["to_addresses"])

        if smtp_config["cc_addresses"]:
            message["Cc"] = ", ".join(smtp_config["cc_addresses"])

        # Subject line
        subject = config.get("subject")
        if not subject:
            status = "PASSED" if result.passed else "FAILED"
            subject = f"[Quivra] Data Quality Check {status}"
        message["Subject"] = subject

        # Build plain text version
        text_body = self._build_text_body(result, config)
        text_part = MIMEText(text_body, "plain")
        message.attach(text_part)

        # Build HTML version if enabled
        if config.get("html_format", True):
            html_body = self._build_html_body(result, config)
            html_part = MIMEText(html_body, "html")
            message.attach(html_part)

        return message

    def _build_text_body(self, result: Any, config: dict[str, Any]) -> str:
        """Build plain text email body."""
        lines = []

        # Header
        status = "✅ PASSED" if result.passed else "❌ FAILED"
        lines.append(f"Data Quality Check: {status}")
        lines.append("=" * 60)
        lines.append("")

        notice = sampling_notice(result)
        if notice:
            lines.extend([f"WARNING: {notice}", ""])

        # Summary section
        if config.get("include_summary", True):
            lines.extend(self._build_text_summary(result))
            lines.append("")

        # Violations section
        if not result.passed and config.get("include_violations", True):
            lines.extend(self._build_text_violations(result, config))
            lines.append("")

        # Footer
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        lines.append("-" * 60)
        lines.append(f"Generated by Quivra at {timestamp}")

        return "\n".join(lines)

    def _build_text_summary(self, result: Any) -> list[str]:
        """Build text summary section."""
        total_results = len(result.results)
        violations_count = len(result.violations)

        lines = ["SUMMARY:", ""]
        lines.append(f"  Total Metrics: {total_results}")
        lines.append(f"  Violations: {violations_count}")

        if result.passed:
            lines.append("  Status: All checks passed")
        else:
            lines.append("  Status: ⚠️ Action required")

        return lines

    def _build_text_violations(self, result: Any, config: dict[str, Any]) -> list[str]:
        """Build text violations section."""
        if not result.violations:
            return []

        max_violations = config.get("max_violations", 10)
        violations = result.violations[:max_violations]

        lines = ["VIOLATIONS:", ""]
        for i, v in enumerate(violations, 1):
            # The keys `api.py` actually builds (see `validate()`):
            # metric, column, value, threshold_type, threshold. This read
            # `metric_name`, `scope`, `actual_value` and `threshold_value` -
            # four names that never exist - so every violation in every email
            # rendered as `1. unknown` / `Actual: N/A >`.
            metric_name = v.get("metric", "unknown")
            scope = v.get("column") or ""
            actual = v.get("value", "N/A")
            threshold_type = v.get("threshold_type", "")
            threshold_value = v.get("threshold")

            # Format violation
            if scope:
                lines.append(f"  {i}. {metric_name} ({scope})")
            else:
                lines.append(f"  {i}. {metric_name}")

            if threshold_type and threshold_value is not None:
                comparison = self._get_comparison_symbol(threshold_type)
                lines.append(f"     Actual: {actual} {comparison} {threshold_value}")

            # A pluggable validator's explanation, which is the only content a
            # failure over a non-numeric value has.
            message = v.get("message")
            if message:
                lines.append(f"     Reason: {message}")

        # Truncation notice
        total_violations = len(result.violations)
        if total_violations > max_violations:
            remaining = total_violations - max_violations
            lines.append("")
            lines.append(f"  ... and {remaining} more violation(s)")

        return lines

    def _build_html_body(self, result: Any, config: dict[str, Any]) -> str:
        """Build HTML email body."""
        status_color = "#28a745" if result.passed else "#dc3545"
        status_text = "✅ PASSED" if result.passed else "❌ FAILED"

        html_parts = [
            "<!DOCTYPE html>",
            '<html lang="en">',
            "<head>",
            '  <meta charset="UTF-8">',
            '  <meta name="viewport" content="width=device-width, initial-scale=1.0">',
            "  <style>",
            "    body { font-family: Arial, sans-serif; line-height: 1.6; color: #333; }",
            "    .container { max-width: 600px; margin: 0 auto; padding: 20px; }",
            "    .header { background: #f8f9fa; padding: 20px; border-left: 4px solid; margin-bottom: 20px; }",
            f"    .header {{ border-color: {status_color}; }}",
            "    .header h1 { margin: 0; font-size: 24px; }",
            "    .summary { background: #f8f9fa; padding: 15px; margin-bottom: 20px; }",
            "    .summary-item { margin: 8px 0; }",
            "    .violations { margin-bottom: 20px; }",
            "    .violation-item { background: #fff3cd; border-left: 3px solid #ffc107; padding: 10px; margin: 10px 0; }",
            "    .footer { color: #6c757d; font-size: 12px; border-top: 1px solid #dee2e6; padding-top: 15px; margin-top: 20px; }",
            "  </style>",
            "</head>",
            "<body>",
            '  <div class="container">',
            '    <div class="header">',
            f"      <h1>Data Quality Check: {status_text}</h1>",
            "    </div>",
        ]

        notice = sampling_notice(result)
        if notice:
            html_parts.append(
                f'    <p class="sampling-warning"><strong>Warning:</strong> '
                f"{html.escape(notice)}</p>"
            )

        # Summary section
        if config.get("include_summary", True):
            html_parts.extend(self._build_html_summary(result))

        # Violations section
        if not result.passed and config.get("include_violations", True):
            html_parts.extend(self._build_html_violations(result, config))

        # Footer
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        html_parts.extend(
            [
                '    <div class="footer">',
                f"      Generated by Quivra at {timestamp}",
                "    </div>",
                "  </div>",
                "</body>",
                "</html>",
            ]
        )

        return "\n".join(html_parts)

    def _build_html_summary(self, result: Any) -> list[str]:
        """Build HTML summary section."""
        total_results = len(result.results)
        violations_count = len(result.violations)
        status = "All checks passed" if result.passed else "⚠️ Action required"

        return [
            '    <div class="summary">',
            "      <h2>Summary</h2>",
            f'      <div class="summary-item"><strong>Total Metrics:</strong> {total_results}</div>',
            f'      <div class="summary-item"><strong>Violations:</strong> {violations_count}</div>',
            f'      <div class="summary-item"><strong>Status:</strong> {status}</div>',
            "    </div>",
        ]

    def _build_html_violations(self, result: Any, config: dict[str, Any]) -> list[str]:
        """Build HTML violations section."""
        if not result.violations:
            return []

        max_violations = config.get("max_violations", 10)
        violations = result.violations[:max_violations]

        html_parts = ['    <div class="violations">', "      <h2>Violations</h2>"]

        for v in violations:
            # Escaped, because a `scope` is a column name and a column name is
            # user data. A CSV header of `<script>alert(1)</script>` produced:
            #
            #   <strong>column_null_percentage (<script>alert(1)</script>)</strong><br>
            #
            # in the body of an HTML email. A bare `&` (a column called `a & b`)
            # is invalid HTML on its own. The comparison symbol is `<` or `>`.
            metric_name = html.escape(str(v.get("metric", "unknown")))
            scope = html.escape(str(v.get("column") or ""))
            actual = html.escape(str(v.get("value", "N/A")))
            threshold_type = v.get("threshold_type", "")
            threshold_value = html.escape(str(v.get("threshold", "")))

            # Format violation
            title = f"{metric_name} ({scope})" if scope else metric_name

            html_parts.append('      <div class="violation-item">')
            html_parts.append(f"        <strong>{title}</strong><br>")

            if threshold_type and v.get("threshold") is not None:
                comparison = html.escape(self._get_comparison_symbol(threshold_type))
                html_parts.append(
                    f"        Actual: {actual} {comparison} {threshold_value}"
                )

            # Escaped like everything else on this path - a validator writes
            # this message and it can quote the offending value.
            message = v.get("message")
            if message:
                html_parts.append(
                    f"        <br>Reason: {html.escape(str(message))}"
                )

            html_parts.append("      </div>")

        # Truncation notice
        total_violations = len(result.violations)
        if total_violations > max_violations:
            remaining = total_violations - max_violations
            html_parts.append(
                f"      <p><em>... and {remaining} more violation(s)</em></p>"
            )

        html_parts.append("    </div>")
        return html_parts

    def _get_comparison_symbol(self, threshold_type: str) -> str:
        """Get comparison symbol for threshold type."""
        symbols = {
            "min": "<",
            "max": ">",
            "eq": "≠",
            "equal": "≠",
        }
        return symbols.get(threshold_type, "vs")

    def _send_email(
        self,
        message: MIMEMultipart,
        smtp_config: dict[str, Any],
        config: dict[str, Any],
    ) -> None:
        """Send email via SMTP."""
        timeout = config.get("timeout", 30)
        masked_from = _mask_email(smtp_config["from_address"])

        try:
            logger.debug(
                f"Sending email notification from {masked_from} to {len(smtp_config['to_addresses'])} recipient(s)"
            )

            # Connect to SMTP server
            smtp: smtplib.SMTP | smtplib.SMTP_SSL
            if smtp_config["use_ssl"]:
                # SSL connection (port 465)
                smtp = smtplib.SMTP_SSL(
                    smtp_config["smtp_host"], smtp_config["smtp_port"], timeout=timeout
                )
            else:
                # Regular connection with optional TLS upgrade
                smtp = smtplib.SMTP(
                    smtp_config["smtp_host"], smtp_config["smtp_port"], timeout=timeout
                )
                smtp.ehlo()
                if smtp_config["use_tls"]:
                    smtp.starttls()
                    smtp.ehlo()

            # Authenticate if credentials provided
            if smtp_config["smtp_username"] and smtp_config["smtp_password"]:
                smtp.login(smtp_config["smtp_username"], smtp_config["smtp_password"])

            # Send email
            smtp.send_message(message)
            smtp.quit()

            logger.info("✓ Email notification sent successfully")

        except smtplib.SMTPAuthenticationError:
            logger.error("SMTP authentication failed - check username/password")
        except smtplib.SMTPException as e:
            logger.error(f"SMTP error: {_mask_credentials(str(e))}")
        except Exception as e:
            logger.error(f"Failed to send email: {_mask_credentials(str(e))}")
