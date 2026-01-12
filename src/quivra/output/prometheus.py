import logging
from typing import Any

from .base import OutputTarget
from .registry import register_output

logger = logging.getLogger(__name__)

try:
    from prometheus_client import (
        CollectorRegistry,
        Gauge,
        push_to_gateway,
        write_to_textfile,
    )

    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False


@register_output("prometheus")
class PrometheusOutput(OutputTarget):
    """
    Export results to Prometheus.

    Can write to a text file (for node_exporter) or push to a PushGateway.

    Config options:
        push_gateway: URL of Prometheus PushGateway (e.g. "http://localhost:9091")
        file_path: Path to write metrics file (e.g. "/var/lib/node_exporter/quivra.prom")
        job: Job name for PushGateway (default: "quivra_validation")
        metric_prefix: Prefix for metric names (default: "quivra")
        grouping_key: Dict of extra grouping keys for PushGateway (optional)
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        if not PROMETHEUS_AVAILABLE:
            logger.warning(
                "Prometheus output requested but 'prometheus_client' is not installed. "
                "Install with 'pip install quivra[observability]'."
            )
            return

        df = result.results
        if df.is_empty():
            return

        # Configuration
        push_gateway = config.get("push_gateway")
        file_path = config.get("file_path")
        job = config.get("job", "quivra_validation")
        prefix = config.get("metric_prefix", "quivra")
        grouping_key = config.get("grouping_key", {})

        if not push_gateway and not file_path:
            logger.warning(
                "Prometheus output configured but neither 'push_gateway' nor 'file_path' "
                "was provided. Skipping export."
            )
            return

        registry = CollectorRegistry()

        # Define metrics
        # Value of the check (actual measurement)
        metric_value = Gauge(
            f"{prefix}_check_value",
            "Value measured by the validation check",
            ["source", "task", "scope", "column", "metric"],
            registry=registry,
        )
        # Pass/Fail status (1 for Pass, 0 for Fail)
        metric_passed = Gauge(
            f"{prefix}_check_passed",
            "Status of the validation check (1=Pass, 0=Fail)",
            ["source", "task", "scope", "column", "metric"],
            registry=registry,
        )

        # Iterate through results and record metrics
        # We convert to dicts for easy iteration
        rows = df.to_dicts()

        for row in rows:
            # Extract labels
            source = str(row.get("source", "unknown"))
            task = str(row.get("task", "unknown"))
            scope = str(row.get("scope", "global"))
            column = str(row.get("column") or "")
            metric_name = str(row.get("metric", "unknown"))

            labels = {
                "source": source,
                "task": task,
                "scope": scope,
                "column": column,
                "metric": metric_name,
            }

            # Record Value
            try:
                val = row.get("value")
                if val is not None and isinstance(val, (int, float)):
                    metric_value.labels(**labels).set(val)
            except Exception:
                pass  # Ignore non-numeric values for the gauge

            # Record Status
            # 'passed' might be boolean or None (if just gathering stats)
            passed = row.get("passed")
            if passed is not None:
                status_val = 1 if passed else 0
                metric_passed.labels(**labels).set(status_val)

        # Export
        if file_path:
            try:
                write_to_textfile(file_path, registry)
                logger.info(f"Prometheus metrics written to {file_path}")
            except Exception as e:
                logger.error(f"Failed to write Prometheus metrics to file: {e}")

        if push_gateway:
            try:
                push_to_gateway(
                    push_gateway, job=job, registry=registry, grouping_key=grouping_key
                )
                logger.info(f"Prometheus metrics pushed to {push_gateway} (job={job})")
            except Exception as e:
                logger.error(f"Failed to push Prometheus metrics to gateway: {e}")
