"""Example custom output targets for Quivra.

This module demonstrates how to create custom output targets that can be
registered via the quivra.outputs entry point.

Output classes must implement the OutputTarget protocol:
- write(result: Any, config: dict[str, Any]) -> None
"""

import json
from typing import Any

# Note: In a real plugin, you would import from quivra
# from quivra.output.base import OutputTarget
# For demonstration, we implement the protocol directly


class ExampleWebhookOutput:
    """
    Example output target that sends results to a webhook.

    This demonstrates a custom output that could POST results
    to an HTTP endpoint for integration with external systems.

    Usage in YAML:
        outputs:
          - type: example_webhook
            url: https://api.example.com/webhook
            headers:
              Authorization: "Bearer ${API_TOKEN}"
            include_details: true

    Register in pyproject.toml:
        [project.entry-points."quivra.outputs"]
        "example_webhook" = "quivra_example_plugin.outputs:ExampleWebhookOutput"
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        """
        Write validation results to a webhook.

        Args:
            result: The ValidationResult object from quivra.api
            config: Configuration dictionary with keys:
                - url: The webhook URL (required)
                - headers: Optional dict of HTTP headers
                - include_details: Whether to include metric details (default: False)
                - timeout: Request timeout in seconds (default: 30)
        """
        import urllib.error
        import urllib.request

        url = config.get("url")
        if not url:
            raise ValueError("ExampleWebhookOutput requires 'url' in config")

        headers = config.get("headers", {})
        include_details = config.get("include_details", False)
        timeout = config.get("timeout", 30)

        # Build payload from result
        # The result object has attributes like:
        # - passed: bool
        # - metrics: dict of metric results
        # - summary: dict with pass/fail counts
        payload = self._build_payload(result, include_details)

        # Prepare request
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", **headers},
            method="POST",
        )

        # Send request
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                status = response.status
                if status >= 400:
                    raise RuntimeError(f"Webhook returned status {status}")
        except urllib.error.URLError as e:
            raise RuntimeError(f"Failed to send to webhook: {e}") from e

    def _build_payload(self, result: Any, include_details: bool) -> dict[str, Any]:
        """Build JSON payload from ValidationResult."""
        payload: dict[str, Any] = {
            "passed": getattr(result, "passed", False),
            "timestamp": self._get_timestamp(),
        }

        # Include summary if available
        if hasattr(result, "summary"):
            payload["summary"] = result.summary

        # Include metric results
        if hasattr(result, "metrics") and include_details:
            payload["metrics"] = {}
            for name, metric_result in result.metrics.items():
                if hasattr(metric_result, "to_dict"):
                    payload["metrics"][name] = metric_result.to_dict()
                else:
                    payload["metrics"][name] = str(metric_result)

        return payload

    def _get_timestamp(self) -> str:
        """Get current timestamp in ISO format."""
        from datetime import datetime, timezone

        return datetime.now(timezone.utc).isoformat()


class ExampleFileOutput:
    """
    Example output target that writes results to a custom file format.

    This demonstrates a simpler custom output that writes to a file.

    Usage in YAML:
        outputs:
          - type: example_file
            path: results/output.txt
            format: summary  # or 'detailed'
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        """
        Write validation results to a file.

        Args:
            result: The ValidationResult object
            config: Configuration dictionary with keys:
                - path: Output file path (required)
                - format: 'summary' or 'detailed' (default: 'summary')
        """
        from pathlib import Path

        path = config.get("path")
        if not path:
            raise ValueError("ExampleFileOutput requires 'path' in config")

        output_format = config.get("format", "summary")
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w") as f:
            if output_format == "detailed":
                self._write_detailed(f, result)
            else:
                self._write_summary(f, result)

    def _write_summary(self, f: Any, result: Any) -> None:
        """Write summary format."""
        passed = getattr(result, "passed", False)
        status = "PASSED" if passed else "FAILED"
        f.write(f"Validation Status: {status}\n")

        if hasattr(result, "summary"):
            f.write(f"Summary: {result.summary}\n")

    def _write_detailed(self, f: Any, result: Any) -> None:
        """Write detailed format."""
        self._write_summary(f, result)
        f.write("\n--- Metric Details ---\n")

        if hasattr(result, "metrics"):
            for name, metric_result in result.metrics.items():
                f.write(f"\n{name}:\n")
                if hasattr(metric_result, "value"):
                    f.write(f"  Value: {metric_result.value}\n")
                if hasattr(metric_result, "passed"):
                    f.write(f"  Passed: {metric_result.passed}\n")
                if hasattr(metric_result, "details") and metric_result.details:
                    f.write(f"  Details: {metric_result.details}\n")
