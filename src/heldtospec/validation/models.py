import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .codes import ValidationErrorCode


@dataclass
class ValidationIssue:
    """Represents a specific issue (error or warning) encountered during validation."""

    code: ValidationErrorCode
    message: str
    context: dict[str, Any] = field(default_factory=dict)
    severity: str = "error"  # "error", "warning"
    suggestion: str | None = None


@dataclass
class MetricValidationResult:
    """Result of a single metric validation against thresholds."""

    name: str
    source: str
    status: str  # "passed", "failed", "skipped", "error"

    # Expected vs Actual (for failed/passed checks)
    expected: dict[str, Any] | None = None
    actual: Any | None = None

    # Context
    column: str | None = None
    message: str | None = None
    duration_ms: float = 0.0

    # Error details
    issue: ValidationIssue | None = None


@dataclass
class SourceValidationInfo:
    """Metadata about a validated data source."""

    name: str
    path: str
    row_count: int | None = None
    column_count: int | None = None
    schema: list[str] | None = None
    load_duration_ms: float = 0.0


@dataclass
class ValidationSummary:
    """Aggregated statistics for a validation run."""

    status: str  # "passed", "failed", "error"
    total_metrics: int
    passed: int
    failed: int
    skipped: int
    error: int
    duration_seconds: float


@dataclass
class ConfigValidationReport:
    """Diagnostic report produced while validating configuration.

    This type is intentionally distinct from :class:`heldtospec.ValidationResult`,
    which represents a completed data-validation run. Keeping the names
    separate prevents configuration diagnostics from leaking into runtime
    result consumers such as outputs, history, and hooks.
    """

    validation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # High-level summary
    summary: ValidationSummary | None = None

    # Detailed results
    sources: list[SourceValidationInfo] = field(default_factory=list)
    metrics: list[MetricValidationResult] = field(default_factory=list)

    # Global errors (not attached to specific metric)
    errors: list[ValidationIssue] = field(default_factory=list)

    metadata: dict[str, Any] = field(default_factory=dict)
