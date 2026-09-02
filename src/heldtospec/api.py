"""HeldToSpec Python API - Programmatic access to data validation.

This module provides a clean Python interface for running HeldToSpec validations
programmatically, without needing to invoke the CLI.

Example:
    A plain block rather than a doctest: it needs a config on disk, and in
    this repository `>>>` means the example is executed and checked. The
    executed version of this walkthrough is `docs/LIBRARY_USAGE.md`, whose
    Python blocks are run in document order by
    `tests/unit/test_library_usage_examples_run.py`.

    .. code-block:: python

        import heldtospec

        result = heldtospec.validate("config.yaml")
        print(f"Passed: {result.passed}")
        print(f"Results: {len(result.results)} metrics evaluated")
        if result.violations:
            print(f"Violations: {len(result.violations)}")
"""

import html as _html
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .evaluator import ThresholdViolation
from typing import Any, ClassVar, Iterable, Iterator, Mapping, cast

import polars as pl

from .config import RootConfig
from .errors import ConfigError, ExitCode
from .metric_loader import discover_and_load_all_metrics
from .metric_result import json_safe
from .redaction import redact_text


@dataclass
class ValidationResult:
    """Result of running HeldToSpec validation.

    Attributes:
        passed: Derived, read-only. True only when the exit code is success.
        results: Polars DataFrame with all metric results
        violations: List of threshold violation dictionaries
        exit_code: Overall exit code, including required-action policy
        validation_exit_code: Data-quality exit code before result actions
        config: The resolved RootConfig that was validated
        config_identity: Deterministic SHA-256 identity of the resolved config
        metadata: Run identity, timing, and producer-specific metadata
        task_outcomes: Ordered terminal outcomes for configured tasks
        action_outcomes: Ordered outcomes for post-validation effects
    """

    results: pl.DataFrame
    violations: list[dict[str, Any]] = field(default_factory=list)
    exit_code: int = 0
    validation_exit_code: int | None = None
    config: RootConfig | None = None
    config_identity: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    task_outcomes: list[dict[str, Any]] = field(default_factory=list)
    action_outcomes: list[dict[str, Any]] = field(default_factory=list)
    #: The `ThresholdViolation` objects behind `violations`, kept because
    #: `convert_to_report` needs the objects while the public `violations`
    #: field is a list of plain dicts. Typed rather than `list[Any]`: the CLI
    #: casts this to `list[ThresholdViolation]` on the way in, and an
    #: unparameterised `Any` made that cast unchecked -- passing the public
    #: `violations` dicts instead raises `AttributeError: 'dict' object has no
    #: attribute 'metric'` at runtime, with nothing to catch it earlier.
    _raw_violations: list["ThresholdViolation"] = field(
        default_factory=list, repr=False
    )

    #: Version of the serialized public result envelope. This is independent
    #: of the package and configuration-schema versions.
    schema_version: ClassVar[str] = "2.0"

    def __post_init__(self) -> None:
        """Make every constructed result a self-identifying envelope."""
        self.exit_code = int(self.exit_code)
        if self.validation_exit_code is None:
            self.validation_exit_code = self.exit_code
        else:
            self.validation_exit_code = int(self.validation_exit_code)
        self.metadata = dict(self.metadata)
        self.metadata.setdefault("run_id", str(uuid.uuid4()))
        self.metadata.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
        if self.config_identity is None and self.config is not None:
            self.config_identity = _config_identity(self.config)

    @classmethod
    def from_pipeline(
        cls,
        results: pl.DataFrame,
        exit_code: int,
        violations: Iterable[Any] = (),
        *,
        config: RootConfig | None = None,
        metadata: Mapping[str, Any] | None = None,
        task_outcomes: Iterable[Mapping[str, Any]] = (),
        action_outcomes: Iterable[Mapping[str, Any]] = (),
    ) -> "ValidationResult":
        """Create the canonical public result from pipeline-domain values.

        The CLI and library API previously performed this conversion
        independently, and configured outputs received a fourth, anonymous
        wrapper type. Keeping conversion here makes output and serialization
        semantics identical for every caller.
        """
        raw_violations = list(violations)
        normalized_violations = [_violation_to_dict(item) for item in raw_violations]
        result = cls(
            results=results,
            violations=normalized_violations,
            exit_code=exit_code,
            config=config,
            metadata=dict(metadata or {}),
            task_outcomes=[dict(item) for item in task_outcomes],
            action_outcomes=[dict(item) for item in action_outcomes],
        )
        result._raw_violations = raw_violations
        return result

    def __iter__(self) -> Iterator[Any]:
        """Yield the historical runner tuple for internal compatibility.

        New code consumes this object directly. Existing integrations that
        unpacked ``run_pipeline`` continue to receive the DataFrame, semantic
        ``ExitCode``, and domain violation objects without creating a second
        runtime result.
        """
        yield self.results
        yield ExitCode(self.exit_code)
        yield self._raw_violations or self.violations

    @property
    def status(self) -> str:
        """Stable machine-readable status derived from semantic exit policy."""
        return _status_for_exit_code(self.exit_code)

    @property
    def records(self) -> list[dict[str, Any]]:
        """Return ordered metric records in the versioned public schema."""
        return build_metric_records(self.results, self.violations)

    def record_action(
        self,
        name: str,
        status: str,
        *,
        error: str | None = None,
        required: bool = False,
        details: Mapping[str, Any] | None = None,
        failure_exit_code: int | ExitCode | None = None,
    ) -> None:
        """Attach an action outcome and apply required-action exit policy.

        ``validation_exit_code`` preserves the data-quality decision. A failed
        required action may make the overall process fail, but cannot rewrite
        that original decision or any metric record.
        """
        self.action_outcomes.append(
            {
                "name": name,
                "status": status,
                "required": required,
                "error": redact_text(error) if error is not None else None,
                "details": dict(details or {}),
            }
        )
        if status == "failure" and required and failure_exit_code is not None:
            self.promote_exit_code(failure_exit_code)

    def promote_exit_code(self, exit_code: int | ExitCode) -> None:
        """Apply an overall failure without changing validation truth.

        Runtime control-flow failures such as cancellation use this directly;
        ordinary result actions reach it through ``record_action`` only when
        the action was declared required.
        """
        candidate = int(exit_code)
        if _exit_precedence(candidate) > _exit_precedence(self.exit_code):
            # `passed` follows from `exit_code`, and SUCCESS has the lowest
            # precedence, so a code that outranks the current one is never
            # SUCCESS and this branch can only ever make the result fail.
            self.exit_code = candidate

    @property
    def passed(self) -> bool:
        """True only when the exit code is success.

        Derived rather than stored. It was a constructor argument that
        `__post_init__` then overwrote with exactly this expression, so
        `ValidationResult(passed=False, ...)` silently produced a result that
        reported `passed=True` -- and two call sites in this repository did
        exactly that. An argument whose value is always discarded cannot be
        supplied correctly, only ignored quietly, so it is no longer accepted:
        a failing result is built by giving it a failing `exit_code`.
        """
        return bool(self.exit_code == ExitCode.SUCCESS)

    def __repr__(self) -> str:
        return (
            f"ValidationResult(passed={self.passed}, "
            f"results={len(self.results)} rows, "
            f"violations={len(self.violations)})"
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert results to a dictionary for serialization."""
        payload = {
            "schema_version": self.schema_version,
            "status": self.status,
            "validation_status": _status_for_exit_code(
                int(
                    self.validation_exit_code
                    if self.validation_exit_code is not None
                    else self.exit_code
                )
            ),
            "passed": self.passed,
            "exit_code": self.exit_code,
            "validation_exit_code": self.validation_exit_code,
            "total_results": len(self.results),
            "config_identity": self.config_identity,
            "metadata": self.metadata,
            "task_outcomes": self.task_outcomes,
            "action_outcomes": self.action_outcomes,
            "violations": self.violations,
            "records": self.records,
            # Kept as the v1 compatibility spelling. New consumers should use
            # `records`, whose required keys do not depend on DataFrame shape.
            "results": self.results.to_dicts(),
        }
        return cast(dict[str, Any], json_safe(payload))

    def to_json(self, *, indent: int | None = 2) -> str:
        """Convert results to standards-compliant JSON."""
        return json.dumps(self.to_dict(), indent=indent, default=str, allow_nan=False)

    def _repr_html_(self) -> str:
        """Rich HTML representation for Jupyter notebooks.

        Returns:
            Formatted HTML table with summary and violations
        """
        # Status badge styling
        if self.passed:
            status_badge = '<span style="background-color: #28a745; color: white; padding: 3px 8px; border-radius: 3px; font-weight: bold;">✓ PASSED</span>'
        else:
            status_badge = '<span style="background-color: #dc3545; color: white; padding: 3px 8px; border-radius: 3px; font-weight: bold;">✗ FAILED</span>'

        # Build HTML
        html_parts = [
            '<div style="font-family: system-ui, -apple-system, sans-serif; border: 1px solid #dee2e6; border-radius: 4px; padding: 15px; margin: 10px 0;">',
            f'<h3 style="margin-top: 0; color: #212529;">HeldToSpec Validation Result {status_badge}</h3>',
            '<div style="margin: 10px 0;">',
            f"<strong>Total Results:</strong> {len(self.results)} metrics evaluated<br>",
            f"<strong>Exit Code:</strong> {self.exit_code}<br>",
        ]

        # Add violations section if any
        if self.violations:
            html_parts.append(
                f'<strong style="color: #dc3545;">Violations:</strong> {len(self.violations)}<br>'
            )
            html_parts.append("</div>")

            # Build violations table
            html_parts.append('<details open style="margin-top: 10px;">')
            html_parts.append(
                '<summary style="cursor: pointer; font-weight: bold; color: #dc3545;">View Violations</summary>'
            )
            html_parts.append(
                '<table style="width: 100%; margin-top: 10px; border-collapse: collapse; font-size: 13px;">'
            )
            html_parts.append(
                '<thead><tr style="background-color: #f8f9fa; border-bottom: 2px solid #dee2e6;">'
                '<th style="padding: 8px; text-align: left;">Metric</th>'
                '<th style="padding: 8px; text-align: left;">Column</th>'
                '<th style="padding: 8px; text-align: right;">Value</th>'
                '<th style="padding: 8px; text-align: left;">Threshold</th>'
                "</tr></thead><tbody>"
            )

            for i, v in enumerate(self.violations):
                row_style = (
                    "background-color: #fff3cd;"
                    if i % 2 == 0
                    else "background-color: #fffbec;"
                )
                # Escape everything: `value` and `threshold` carry data-derived
                # content, so an untrusted dataset could otherwise inject markup
                # into a notebook that renders this result.
                metric = _html.escape(str(v.get("metric", "")))
                column = _html.escape(str(v.get("column", "") or "—"))
                value = _html.escape(str(v.get("value", "")))
                threshold_type = _html.escape(str(v.get("threshold_type", "")))
                threshold = _html.escape(str(v.get("threshold", "")))
                threshold_str = f"{threshold_type} {threshold}"

                html_parts.append(
                    f'<tr style="{row_style}">'
                    f'<td style="padding: 6px;">{metric}</td>'
                    f'<td style="padding: 6px;">{column}</td>'
                    f'<td style="padding: 6px; text-align: right; font-family: monospace;">{value}</td>'
                    f'<td style="padding: 6px;">{threshold_str}</td>'
                    "</tr>"
                )

            html_parts.append("</tbody></table>")
            html_parts.append("</details>")
        else:
            html_parts.append("</div>")

        # Add results preview
        if len(self.results) > 0:
            html_parts.append('<details style="margin-top: 10px;">')
            html_parts.append(
                '<summary style="cursor: pointer; font-weight: bold;">View Results Preview (first 5 rows)</summary>'
            )
            html_parts.append('<div style="margin-top: 10px; overflow-x: auto;">')

            # Convert first 5 rows to HTML using Polars' built-in method
            try:
                # Limit to first 5 rows for preview
                preview_df = self.results.head(5)
                # Use Polars' internal HTML representation with some styling
                df_html = preview_df._repr_html_()
                html_parts.append(df_html)
            except Exception:
                # Fallback if _repr_html_ not available
                html_parts.append(f"<pre>{self.results.head(5)}</pre>")

            html_parts.append("</div>")
            html_parts.append("</details>")

        html_parts.append("</div>")
        return "".join(html_parts)


def validate(
    config: str | Path | RootConfig,
    validate_config_only: bool = False,
) -> ValidationResult:
    """Run HeldToSpec validation on a configuration.

    This is the main entry point for programmatic access to HeldToSpec.

    Args:
        config: Path to a YAML config file, or a RootConfig object
        validate_config_only: If True, only validate the config without running
            the actual metric evaluation

    Returns:
        ValidationResult containing all metric results and violation information

    Raises:
        ConfigError: If the configuration is invalid
        HeldToSpecError: If an error occurs during validation

    Note:
        A config's ``outputs:`` block is **not** executed here. This function
        runs the checks and hands back the result; writing that result to a
        file, a webhook or a chat channel is the CLI's job. The same config
        that produces ``results.json`` under ``heldtospec -c`` produces no file
        through this call, and ``action_outcomes`` comes back empty.

        To dispatch them yourself, resolve each entry against the output
        registry::

            from heldtospec.output import output_registry

            result = heldtospec.validate("config.yaml")
            for entry in result.config.outputs:
                output_registry.get(entry["type"])().write(result, entry)

    Example:
        Needs a config on disk, so it is a plain block; see
        `docs/LIBRARY_USAGE.md` for the executed version.

        .. code-block:: python

            result = heldtospec.validate("config.yaml")
            if not result.passed:
                for v in result.violations:
                    print(f"{v['metric']}: {v['value']} violated {v['threshold']}")
    """
    from .cli.main import load_configs_from_paths, run_pipeline

    # Discover and load all metrics
    discover_and_load_all_metrics()

    # Load config if path provided
    if isinstance(config, (str, Path)):
        config_path = Path(config)
        cfg = load_configs_from_paths([config_path])
    elif isinstance(config, RootConfig):
        cfg = config
    else:
        raise ConfigError(
            f"config must be a path string, Path, or RootConfig, got {type(config)}"
        )

    # Run the pipeline
    pipeline_result = run_pipeline(cfg, validate_only=validate_config_only)
    if isinstance(pipeline_result, ValidationResult):
        return pipeline_result

    # Compatibility for alternate runners supplied by callers/tests.
    results_df, exit_code, raw_violations = pipeline_result
    return ValidationResult.from_pipeline(
        results_df, exit_code, raw_violations, config=cfg
    )


def validate_config(config: str | Path | RootConfig) -> bool:
    """Validate a configuration without running metrics.

    Args:
        config: Path to a YAML config file, or a RootConfig object

    Returns:
        True if configuration is valid

    Raises:
        ConfigError: If configuration is invalid
    """
    result = validate(config, validate_config_only=True)
    return result.exit_code == 0


def _violation_to_dict(violation: Any) -> dict[str, Any]:
    """Normalize threshold violations at the public result boundary."""
    if isinstance(violation, Mapping):
        # `message` has to be present here too, or the key is guaranteed only
        # for violations that arrive as objects and a consumer following
        # LIBRARY_USAGE.md with `violation["message"]` raises KeyError on the
        # other path. `setdefault` so a dict that already carries one keeps it.
        normalized = dict(violation)
        normalized.setdefault("message", None)
        return normalized
    return {
        "metric": getattr(violation, "metric", "unknown"),
        "column": getattr(violation, "column", None),
        "value": getattr(violation, "value", None),
        "threshold_type": getattr(violation, "threshold_type", "unknown"),
        "threshold": getattr(violation, "threshold", None),
        # The reason, when the bound alone does not carry it. Dropping this key
        # meant every output - json, junit, Slack, Teams, email - rendered a
        # pluggable validator's failure without the explanation it had written,
        # while the text sat intact on the internal object. For a validator
        # failure over a non-numeric value the loss is total: `threshold_type`
        # is then the validator's own name and `threshold` is the value again,
        # so the message is the only content. Always present, `None` for an
        # ordinary threshold violation, so the dict shape does not vary.
        "message": getattr(violation, "message", None),
    }


def _status_for_exit_code(exit_code: int) -> str:
    statuses = {
        int(ExitCode.SUCCESS): "success",
        int(ExitCode.CONFIG_ERROR): "config_error",
        int(ExitCode.DATA_ERROR): "data_error",
        int(ExitCode.THRESHOLD_VIOLATION): "violation",
        int(ExitCode.METRIC_ERROR): "metric_error",
        int(ExitCode.UNEXPECTED_ERROR): "unexpected_error",
        int(ExitCode.PARTIAL_SUCCESS): "partial",
        int(ExitCode.PLUGIN_ERROR): "plugin_error",
        int(ExitCode.TIMEOUT_ERROR): "timeout",
        int(ExitCode.CANCELLED): "cancelled",
    }
    return statuses.get(int(exit_code), "unexpected_error")


def _exit_precedence(exit_code: int) -> int:
    """Return the normative severity rank for a semantic exit code.

    This is deliberately not numeric order: threshold violations have code 3
    but rank below partial execution (6), while configuration and plugin
    failures outrank data and metric failures. Unknown codes are treated as
    unexpected execution failures instead of either success or cancellation.
    """
    ranks = {
        int(ExitCode.SUCCESS): 0,
        int(ExitCode.THRESHOLD_VIOLATION): 1,
        int(ExitCode.PARTIAL_SUCCESS): 2,
        int(ExitCode.DATA_ERROR): 3,
        int(ExitCode.METRIC_ERROR): 3,
        int(ExitCode.UNEXPECTED_ERROR): 3,
        int(ExitCode.CONFIG_ERROR): 4,
        int(ExitCode.PLUGIN_ERROR): 4,
        int(ExitCode.TIMEOUT_ERROR): 5,
        int(ExitCode.CANCELLED): 6,
    }
    return ranks.get(int(exit_code), 3)


def _config_identity(config: RootConfig) -> str:
    canonical = json.dumps(
        config.model_dump(mode="json", by_alias=True, exclude_none=True),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return sha256(canonical.encode("utf-8")).hexdigest()


def _comparable_value(value: Any) -> str:
    # DataFrame construction may coerce a mixed metric-value column to UTF-8,
    # while threshold evaluation retains the original numeric value. Treat
    # equivalent numeric spellings (``"25"``, ``25`` and ``25.0``) as the
    # same value so a violation marks its canonical record as failed.
    if not isinstance(value, bool):
        try:
            return json.dumps(float(value), allow_nan=False)
        except (TypeError, ValueError):
            pass
    return json.dumps(json_safe(value), sort_keys=True, default=str)


def _metric_identity(metric_name: Any) -> dict[str, Any]:
    name = str(metric_name or "unknown")
    try:
        from .registry import get_metric_metadata

        metadata = get_metric_metadata(name)
        module = metadata.callable.__module__
    except (ConfigError, KeyError):
        module = "heldtospec.pipeline"

    package = (
        "heldtospec"
        if module == "heldtospec" or module.startswith("heldtospec.")
        else module.split(".", 1)[0]
    )
    return {"name": name, "plugin": package, "module": module}


def build_metric_records(
    results: pl.DataFrame, violations: Iterable[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Ordered metric records, one per row of `results`, carrying pass/fail.

    Module-level rather than only a `ValidationResult` property because the
    tabular output writers need the same per-row status and must not compute
    it a second way - two implementations of "did this row violate its
    threshold" are two implementations that can disagree.
    """
    violation_keys = {
        (
            item.get("metric"),
            item.get("column"),
            _comparable_value(item.get("value")),
        )
        for item in violations
    }
    return [_normalize_metric_record(row, violation_keys) for row in results.to_dicts()]


def _normalize_metric_record(
    row: Mapping[str, Any],
    violations: set[tuple[Any, Any, str]],
) -> dict[str, Any]:
    metric = row.get("metric", "unknown")
    column = row.get("column")
    value = row.get("value")
    error = row.get("error")
    is_error = (
        bool(error) or str(value).startswith("ERROR:") or str(metric).endswith("_ERROR")
    )
    is_violation = (metric, column, _comparable_value(value)) in violations
    if is_error:
        status = "error"
    elif is_violation:
        status = "failed"
    elif value is None:
        status = "skipped"
    else:
        status = "passed"

    details = row.get("details", {})
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except json.JSONDecodeError:
            details = {"text": details}
    elif details is None:
        details = {}

    reserved = {
        "task",
        "task_name",
        "dataset",
        "metric",
        "scope",
        "column",
        "value",
        "status",
        "duration_ms",
        "details",
        "error",
        "metric_identity",
    }
    slice_identity = {
        key: field_value for key, field_value in row.items() if key not in reserved
    }
    return cast(
        dict[str, Any],
        json_safe(
            {
                "task": row.get("task", row.get("task_name", "unknown")),
                "dataset": row.get("dataset"),
                "metric": metric,
                "scope": row.get("scope"),
                "column": column,
                "slice": slice_identity,
                "value": value,
                "status": status,
                "duration_ms": float(row.get("duration_ms", 0.0) or 0.0),
                "details": details,
                "error": str(error) if error is not None else None,
                "metric_identity": _metric_identity(metric),
            }
        ),
    )
