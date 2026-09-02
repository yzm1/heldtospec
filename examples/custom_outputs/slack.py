import json
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from heldtospec.log import logger
from heldtospec.output import OutputTarget, register_output


# Registered under `example_slack` rather than `slack`: HeldToSpec ships an
# output of that name, and `register_output` refuses a duplicate unless
# `override=True`. This example is about writing a *new* output, so it takes
# a name of its own instead of replacing a built-in.
@register_output("example_slack")
class SlackOutput(OutputTarget):
    """
    Output plugin that sends a summary to Slack via Incoming Webhook.
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        webhook_url = config.get("webhook_url")
        channel = config.get("channel")

        if not webhook_url:
            raise ValueError("Slack output requires 'webhook_url' parameter")

        df = result.results
        violations = result.violations
        passed = result.passed

        # Build Slack Block Kit message
        status_emoji = ":white_check_mark:" if passed else ":x:"
        status_text = "Passed" if passed else "Failed"

        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"{status_emoji} HeldToSpec Validation {status_text}",
                },
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Total Metrics:*\n{len(df)}"},
                    {"type": "mrkdwn", "text": f"*Violations:*\n{len(violations)}"},
                ],
            },
        ]

        if violations:
            violation_text = "*Top Violations:*\n"
            for v in violations[:5]:  # Limit to top 5
                violation_text += f"• {v.get('metric')} on {v.get('column')}: {v.get('value')} (Threshold: {v.get('threshold')})\n"

            if len(violations) > 5:
                violation_text += f"...and {len(violations) - 5} more."

            blocks.append(
                {"type": "section", "text": {"type": "mrkdwn", "text": violation_text}}
            )

        payload = {"blocks": blocks}
        if channel:
            payload["channel"] = channel

        json_data = json.dumps(payload).encode("utf-8")
        req = Request(
            webhook_url, data=json_data, headers={"Content-Type": "application/json"}
        )

        try:
            with urlopen(req) as response:
                logger.info(f"Slack notification sent. Status: {response.status}")
        except URLError as e:
            logger.error(f"Failed to send Slack notification: {e}")
