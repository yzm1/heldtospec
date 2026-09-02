"""Example custom output targets for HeldToSpec.

This module demonstrates how to create custom output targets that can be
registered via the heldtospec.outputs entry point.

Output classes must implement the OutputTarget protocol:
- write(result: Any, config: dict[str, Any]) -> None
"""

import json
from typing import Any

# Note: In a real plugin, you would import from heldtospec
# from heldtospec.output.base import OutputTarget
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
        [project.entry-points."heldtospec.outputs"]
        "example_webhook" = "heldtospec_example_plugin.outputs:ExampleWebhookOutput"
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        """
        Write validation results to a webhook.

        Args:
            result: The ValidationResult object from heldtospec.api
            config: Configuration dictionary with keys:
                - url: The webhook URL (required)
                - headers: Optional dict of HTTP headers
                - include_details: Whether to include metric details (default: False)
                - timeout: Request timeout in seconds (default: 30)
        """
        import urllib.error
        import urllib.parse
        import urllib.request

        url = config.get("url")
        if not url:
            raise ValueError("ExampleWebhookOutput requires 'url' in config")

        headers = config.get("headers", {})
        include_details = config.get("include_details", False)
        timeout = config.get("timeout", 30)

        # Build payload from result.
        #
        # A `heldtospec.api.ValidationResult` carries exactly:
        #   passed      bool
        #   results     polars.DataFrame - one row per metric evaluated, with
        #               columns task_name, metric, column, value, and
        #               optionally details / error plus metadata columns
        #   violations  list[dict] - each {metric, column, value,
        #               threshold_type, threshold}
        #   exit_code   ExitCode
        #   config      the loaded RootConfig
        #   metadata    run-level metadata such as timestamp and duration
        #
        # There is no `metrics` dict and no `summary`. This example used to read
        # both, guarded by hasattr, so `include_details: true` silently sent
        # nothing but `passed` and a timestamp.
        payload = self._build_payload(result, include_details)

        # Only http(s). `urlopen` will happily accept `file://`, which turns a
        # webhook URL from a config file into a local-file read, and custom
        # schemes can do stranger things. This is example code others copy, so
        # it checks rather than assuming the URL is well-intentioned.
        scheme = urllib.parse.urlsplit(url).scheme
        if scheme not in ("http", "https"):
            raise ValueError(
                f"Webhook URL must be http or https, got {scheme!r} in {url!r}"
            )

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
            # Scheme is checked above; bandit flags urlopen statically.
            with urllib.request.urlopen(  # nosec B310
                req, timeout=timeout
            ) as response:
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

        # A summary you compute, rather than one you hope exists.
        results = getattr(result, "results", None)
        violations = getattr(result, "violations", []) or []
        payload["summary"] = {
            "metrics_evaluated": 0 if results is None else results.height,
            "violations": len(violations),
        }

        # Every violation, always - they are the reason anyone reads an alert.
        payload["violations"] = violations

        # The full per-metric rows only when asked for: one dict per row of the
        # results frame, which is what `include_details` is for.
        if include_details and results is not None:
            payload["metrics"] = results.to_dicts()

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

        # Computed from `results` and `violations`; there is no `summary`
        # attribute on a ValidationResult (see _build_payload above).
        results = getattr(result, "results", None)
        violations = getattr(result, "violations", []) or []
        evaluated = 0 if results is None else results.height
        f.write(f"Metrics evaluated: {evaluated}\n")
        f.write(f"Violations: {len(violations)}\n")

    def _write_detailed(self, f: Any, result: Any) -> None:
        """Write detailed format."""
        self._write_summary(f, result)
        f.write("\n--- Metric Details ---\n")

        # Iterate the results DataFrame, not a `metrics` dict - the latter does
        # not exist, and because this was hasattr-guarded the detailed format
        # wrote its header and then nothing at all.
        results = getattr(result, "results", None)
        if results is not None:
            for row in results.iter_rows(named=True):
                name = row.get("metric", "unknown")
                column = row.get("column")
                suffix = f" [{column}]" if column else ""
                f.write(f"\n{name}{suffix}:\n")
                f.write(f"  Value: {row.get('value')}\n")
                if row.get("details"):
                    f.write(f"  Details: {row['details']}\n")
                if row.get("error"):
                    f.write(f"  Error: {row['error']}\n")

        violations = getattr(result, "violations", []) or []
        if violations:
            f.write("\n--- Violations ---\n")
            for v in violations:
                f.write(
                    f"  {v.get('metric')} ({v.get('column')}): "
                    f"{v.get('value')} vs {v.get('threshold_type')} "
                    f"{v.get('threshold')}\n"
                )
