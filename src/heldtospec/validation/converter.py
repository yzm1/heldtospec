import uuid
from datetime import datetime, timezone
from typing import Any

import polars as pl

from ..config import RootConfig
from ..evaluator import ExitCode, ThresholdViolation
from .codes import ValidationErrorCode
from .models import (
    ConfigValidationReport,
    MetricValidationResult,
    SourceValidationInfo,
    ValidationIssue,
    ValidationSummary,
)


def _sources_covered(
    rows: list[dict[str, Any]], config: RootConfig | None
) -> list[SourceValidationInfo]:
    """The data sources this run actually produced results for.

    `ConfigValidationReport.sources` was never populated by anything, so every
    structured report carried `sources: []` however many sources the run read,
    and `SourceValidationInfo` -- exported in `heldtospec.validation.__all__` --
    was a public type no code path ever constructed.

    Sources are taken from the results rather than from the config, because the
    report describes what ran: a config may define a source that no task uses,
    and listing it would overstate what was checked. Paths come from the config,
    joined when a source is assembled from several files.

    The optional statistics on `SourceValidationInfo` -- row counts, schema,
    load duration -- are left unset. They are not available here, and inventing
    them would be worse than their absence.
    """
    paths: dict[str, str] = {}
    for definition in (config.data_sources if config else None) or []:
        files = getattr(definition, "files", None) or []
        paths[definition.name] = ", ".join(
            str(file.path) for file in files if getattr(file, "path", None)
        )

    seen: list[str] = []
    for row in rows:
        name = row.get("dataset")
        if isinstance(name, str) and name not in seen:
            seen.append(name)
    return [SourceValidationInfo(name=name, path=paths.get(name, "")) for name in seen]


def convert_to_report(
    results_df: pl.DataFrame,
    violations: list[ThresholdViolation],
    exit_code: int,
    config: RootConfig | None = None,
) -> ConfigValidationReport:
    """
    Convert pipeline-domain values into the diagnostic report format.

    Runtime consumers use :class:`heldtospec.ValidationResult`; this converter is
    retained only for the YAML and JUnit diagnostic renderers.
    """
    metrics: list[MetricValidationResult] = []

    # Map violations for easy lookup
    # Key: (source/task?, scope?, metric, column?) -> Violation
    # Violations in `evaluator.py` don't strictly link back to row indices easily unless we match keys.
    # ThresholdViolation definition: metric, value, threshold, operator, column, maybe source implied by context?
    # Actually, `check_thresholds` in evaluator just looks at list of dicts.

    # To join efficiently, we can iterate the dataframe rows.
    # But checking if a row corresponds to a violation might be tricky if keys aren't unique.
    # However, `check_thresholds` returns the violations found in the input list.

    # Let's verify ThresholdViolation structure.
    # It has: metric, column, value, threshold, threshold_type.
    # It might lack 'source' or 'scope' if the threshold check didn't preserve it.

    # Assuming we can iterate results and determine status.

    if results_df.is_empty():
        return ConfigValidationReport(
            validation_id=str(uuid.uuid4()),
            timestamp=datetime.now(timezone.utc),
            summary=ValidationSummary(
                status="passed" if exit_code == ExitCode.SUCCESS else "failed",
                total_metrics=0,
                passed=0,
                failed=0,
                error=0,
                skipped=0,
                duration_seconds=0,
            ),
            metrics=[],
            errors=[],
        )

    # Convert to dicts for iteration
    rows = results_df.to_dicts()

    passed_count = 0
    failed_count = 0
    error_count = 0
    skipped_count = 0
    total_duration_ms = 0.0

    for row in rows:
        raw_metric_name = row.get("metric")
        metric_name = raw_metric_name if isinstance(raw_metric_name, str) else "unknown"
        # `dataset`, not `source`: the results frame has never had a `source`
        # column, so this returned None on every row and every metric in every
        # structured report was attributed to a source called "unknown". That
        # reached JUnit, which CI systems ingest, collapsing separate datasets
        # into one `<testsuite name="unknown">`.
        raw_source = row.get("dataset")  # Task data source name
        source = raw_source if isinstance(raw_source, str) else "unknown"
        raw_column = row.get("column")
        column = raw_column if isinstance(raw_column, str) else None
        value = row.get("value")
        error_msg = row.get("error")
        # `duration_ms`, for the same reason: no `execution_time_ms` column
        # exists, so every duration defaulted to 0 -- JUnit `time="0.000"` on
        # every case, while `--format json` of the same run showed real
        # timings.
        duration_ms = row.get("duration_ms", 0)

        # Track total execution time
        if duration_ms:
            total_duration_ms += float(duration_ms)

        # Determine status
        status = "passed"
        issue = None
        expected: dict[str, Any] | None = None
        actual = value

        # Check for skipped metrics (value is None without an error)
        if value is None and not error_msg:
            status = "skipped"
            skipped_count += 1
        # Check for error — either explicit error_msg, "ERROR:" value prefix, or error sentinel metric names
        elif (
            error_msg
            or str(value).startswith("ERROR:")
            or (isinstance(metric_name, str) and metric_name.endswith("_ERROR"))
        ):
            status = "error"
            error_count += 1
            issue = ValidationIssue(
                code=ValidationErrorCode.METRIC_EXECUTION_ERROR,
                message=error_msg or str(value),
                severity="error",
                context={"source": source, "metric": metric_name},
            )
        else:
            # Check for violation
            # We iterate violations to find match. This is O(N*M) but N,M are small usually.
            # A better way is if results had a 'violation' flag, but they don't yet.
            matched_violation = None
            for v in violations:
                # Match metric and column; compare values numerically when possible
                # since ThresholdViolation stores floats but the DF value is a string.
                def _val_eq(a: Any, b: Any) -> bool:
                    if a == b:
                        return True
                    try:
                        return float(a) == float(b)
                    except (ValueError, TypeError):
                        return str(a) == str(b)

                if (
                    v.metric == metric_name
                    and v.column == column
                    and _val_eq(v.value, value)
                ):
                    # Good enough match?
                    matched_violation = v
                    break

            if matched_violation:
                status = "failed"
                failed_count += 1
                expected = {
                    "operator": matched_violation.threshold_type,
                    "value": matched_violation.threshold,
                }
                issue = ValidationIssue(
                    code=ValidationErrorCode.THRESHOLD_VIOLATION,
                    message=f"Value {value} violated {matched_violation.threshold_type} {matched_violation.threshold}",
                    severity="error",
                    context={"threshold": matched_violation.threshold},
                )
            else:
                passed_count += 1

        metrics.append(
            MetricValidationResult(
                name=metric_name,
                source=source,
                status=status,
                expected=expected,
                actual=actual,
                column=column,
                duration_ms=duration_ms or 0,
                message=issue.message if issue else None,
                issue=issue,
            )
        )

    summary = ValidationSummary(
        status="failed" if (failed_count > 0 or error_count > 0) else "passed",
        total_metrics=len(metrics),
        passed=passed_count,
        failed=failed_count,
        skipped=skipped_count,
        error=error_count,
        duration_seconds=total_duration_ms / 1000.0,
    )

    return ConfigValidationReport(
        validation_id=str(uuid.uuid4()),
        timestamp=datetime.now(timezone.utc),
        summary=summary,
        sources=_sources_covered(rows, config),
        metrics=metrics,
        errors=[],  # Pipeline errors separate?
    )
