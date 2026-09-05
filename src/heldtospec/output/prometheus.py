import logging
from pathlib import Path
from typing import Any

from ..api import ValidationResult
from ..errors import OutputWriteError, _mask_credentials
from .base import OutputTarget, create_with_mode, resolve_file_mode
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
        file_path: Path to write metrics file (e.g. "/var/lib/node_exporter/heldtospec.prom").
            `path` is accepted as an alias, matching every other file-writing
            output; `file_path` wins if both are given.
        job: Job name for PushGateway (default: "heldtospec_validation")
        metric_prefix: Prefix for metric names (default: "heldtospec")
        grouping_key: Dict of extra grouping keys for PushGateway (optional)

    Labels: source, task, scope, column, metric. **`source` is always
    "unknown"** - nothing in the results frame carries the dataset name, so
    there is nothing to populate it from. The label is kept rather than removed
    because dropping one would change the series signature of every existing
    dashboard; see IC-81.
    """

    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        if not PROMETHEUS_AVAILABLE:
            logger.warning(
                "Prometheus output requested but 'prometheus_client' is not installed. "
                "Install with 'pip install heldtospec[observability]'."
            )
            return

        df = result.results
        if df.is_empty():
            return

        # Configuration
        push_gateway = config.get("push_gateway")
        # `path` is accepted as an alias. Every other file-writing output
        # bundled with heldtospec - json, csv, parquet, junit, s3 - spells this
        # `path`, and this plugin alone spelled it `file_path`. `outputs` is a
        # bare `list[dict[str, Any]]`, so nothing rejected the wrong key: a
        # config saying `{type: prometheus, path: ...}` exited 0, wrote no file,
        # and said so only in a WARNING among the INFO lines. In CI that reads
        # as a passing run whose metrics export had quietly stopped.
        file_path = config.get("file_path") or config.get("path")
        if (
            config.get("file_path")
            and config.get("path")
            and config["file_path"] != config["path"]
        ):
            logger.warning(
                "Prometheus output has both 'file_path' (%s) and 'path' (%s); "
                "using 'file_path'.",
                config["file_path"],
                config["path"],
            )
        job = config.get("job", "heldtospec_validation")
        prefix = config.get("metric_prefix", "heldtospec")
        grouping_key = config.get("grouping_key", {})

        if not push_gateway and not file_path:
            logger.warning(
                "Prometheus output configured but none of 'push_gateway', "
                "'file_path' or 'path' was provided. Nothing was exported."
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

        # Pass/fail is not a column of the results frame - thresholds are
        # evaluated separately and reported as violations. `junit.py` builds
        # exactly this lookup from the same data; without it `check_passed` was
        # never populated at all (see below).
        # Keyed on the measured value as well as (metric, column): a violation
        # dict carries no task name (api.py builds exactly metric, column,
        # value, threshold_type, threshold), so two tasks running the same check
        # on the same column are otherwise indistinguishable and both would be
        # marked failing when only one was. Matching the value attributes it
        # correctly whenever the two tasks measured differently, which is the
        # case that matters. See IC-82 for the root cause.
        violation_keys = {
            (v.get("metric"), v.get("column"), v.get("value"))
            for v in (getattr(result, "violations", None) or [])
        }

        # Iterate through results and record metrics
        # We convert to dicts for easy iteration
        rows = df.to_dicts()

        for row in rows:
            # Extract labels.
            #
            # `task_name` is the column the pipeline emits; this read `task`,
            # which does not exist, so every series was labelled
            # `task="unknown"` - and a label set that is identical for two
            # tasks is ONE series in Prometheus. Two tasks measuring row_count
            # produced:
            #
            #   heldtospec_check_value{...,source="unknown",task="unknown"} 200.0
            #
            # a single sample, the first task's 100.0 silently overwritten.
            source = str(row.get("source", "unknown"))
            task = str(row.get("task_name") or row.get("task") or "unknown")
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

            # Record Status.
            #
            # This read `row.get("passed")`, and there is no `passed` column in
            # the results frame - so the gauge an operator would actually alert
            # on was never set. `heldtospec_check_passed` did not appear in the
            # exported textfile at all, even with a violation present.
            #
            # A row is failing if a violation names its (metric, column). Rows
            # with no threshold configured are reported as passing, which is
            # what "nothing was violated" means for an alerting gauge; the
            # distinction between "passed" and "not thresholded" is available
            # from `check_value` plus the config.
            raw_passed = row.get("passed")
            if raw_passed is not None:
                status_val = 1 if raw_passed else 0
            else:
                key = (metric_name, row.get("column"), row.get("value"))
                status_val = 0 if key in violation_keys else 1
            metric_passed.labels(**labels).set(status_val)

        self._export(
            registry,
            config,
            file_path=file_path,
            push_gateway=push_gateway,
            job=job,
            grouping_key=grouping_key,
        )

    def _export(
        self,
        registry: Any,
        config: dict[str, Any],
        *,
        file_path: str | None,
        push_gateway: str | None,
        job: str,
        grouping_key: dict[str, str] | None,
    ) -> None:
        """Write the file, push to the gateway, and report what failed.

        Extracted from `write` because reporting these failures at all took
        that method over the 180-line maintainability limit.
        """
        # Export
        #
        # Both branches used to log their failure and return normally, so a
        # `required: true` prometheus output that could not be written left
        # the run reporting success -- the one bundled output for which
        # `required` did nothing. Failures are collected rather than raised on
        # the spot so that configuring a file *and* a gateway still attempts
        # both, and the error names everything that failed.
        failures: list[str] = []

        if file_path:
            try:
                # `write_to_textfile` writes through a temporary file and
                # renames it, so the mode has to be reapplied afterwards -- a
                # file created here beforehand is not the one that survives.
                write_to_textfile(file_path, registry)
                create_with_mode(Path(file_path), resolve_file_mode(config))
                logger.info(f"Prometheus metrics written to {file_path}")
            except Exception as e:
                logger.error(f"Failed to write Prometheus metrics to file: {e}")
                failures.append(f"could not write {file_path}: {e}")

        if push_gateway:
            try:
                push_to_gateway(
                    push_gateway, job=job, registry=registry, grouping_key=grouping_key
                )
                logger.info(
                    "Prometheus metrics pushed to %s (job=%s)",
                    _mask_credentials(str(push_gateway)),
                    job,
                )
            except Exception as e:
                # A PushGateway URL may carry basic-auth credentials, and the
                # exception text routinely repeats the URL it failed on.
                masked = _mask_credentials(str(e))
                logger.error("Failed to push Prometheus metrics to gateway: %s", masked)
                failures.append(f"could not push to gateway: {masked}")

        if failures:
            # `from None`: a PushGateway URL may carry basic-auth credentials
            # and the original exception text repeats the URL it failed on, so
            # the masked message must not be chained to an unmasked cause.
            raise OutputWriteError(
                "Prometheus output failed -- " + "; ".join(failures)
            ) from None
