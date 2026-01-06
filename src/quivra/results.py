from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

import polars as pl

# from .validation.models import ThresholdViolation
# To avoid ImportErrors until refactoring, typing usage only or import from evaluator
# However, evaluator imports might accept circular if inside methods, but this is top level.
# For now, let's redefine it or move it.
# Actually, let's try importing from evaluator if it works.
from .evaluator import ThresholdViolation
from .metric_result import MetricResult


class ExecutionStatus(str, Enum):
    """Status of an execution unit (metric, task, pipeline)."""

    SUCCESS = "success"
    FAILURE = "failure"
    PARTIAL = "partial"  # e.g. some metrics failed, others passed
    SKIPPED = "skipped"
    CANCELLED = "cancelled"
    ERROR = "error"  # Unexpected error (exception)


class DegradationMode(str, Enum):
    """Controls how the pipeline handles failures."""

    STRICT = "strict"  # Stop execution on any error
    ALLOW_PARTIAL = "allow_partial"  # Continue executing other independent tasks


@dataclass
class TaskResult:
    """Result of a single analysis task execution."""

    task_name: str
    status: ExecutionStatus
    # Raw result records (one per metric/slice execution)
    records: list[dict[str, Any]] = field(default_factory=list)
    # List of violations
    violations: list[ThresholdViolation] = field(default_factory=list)
    error: str | None = None
    duration_seconds: float = 0.0

    @property
    def is_success(self) -> bool:
        return self.status == ExecutionStatus.SUCCESS


@dataclass
class RunResult:
    """Aggregated result of a pipeline run."""

    status: ExecutionStatus
    tasks: list[TaskResult] = field(default_factory=list)
    global_errors: list[str] = field(default_factory=list)
    start_time: float = 0.0
    end_time: float = 0.0

    @property
    def duration_seconds(self) -> float:
        return self.end_time - self.start_time

    @property
    def metric_count(self) -> int:
        return sum(len(t.records) for t in self.tasks)

    @property
    def violation_count(self) -> int:
        return sum(len(t.violations) for t in self.tasks)
