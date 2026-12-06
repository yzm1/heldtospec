import json
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from heldtospec.log import logger
from heldtospec.output import OutputTarget, register_output


# Registered under `demo_webhook` rather than `webhook`: HeldToSpec ships an
# output of that name, and `register_output` refuses a duplicate unless
# `override=True`. This example is about writing a *new* output, so it takes
# a name of its own instead of replacing a built-in. Not `example_webhook`
# either: the plugin template (examples/plugin-template) registers that one.
@register_output("demo_webhook")
class WebhookOutput(OutputTarget):
    """
    Output plugin that sends validation results to a webhook URL.
    Uses standard library to avoid adding 'requests' dependency to core examples.
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        url = config.get("url")
        if not url:
            raise ValueError("Webhook output requires 'url' parameter")

        # Convert results to list of dicts
        # 'result' is the ValidationResult object, 'result.results' is the Polars DataFrame
        df = result.results
        data = df.to_dicts()

        payload = {
            "summary": {
                "passed": result.passed,
                "total_metrics": len(df),
                "violations": len(result.violations),
            },
            "results": data,
        }

        json_data = json.dumps(payload).encode("utf-8")

        req = Request(url, data=json_data, headers={"Content-Type": "application/json"})

        try:
            # In a real scenario, you might want to handle timeouts and retries
            with urlopen(req) as response:
                logger.info(f"Webhook sent to {url}. Status: {response.status}")
        except URLError as e:
            logger.error(f"Failed to send webhook to {url}: {e}")
            # We don't raise here to avoid failing the whole pipeline if just reporting fails
            # But depending on requirements, you might want to raise.
