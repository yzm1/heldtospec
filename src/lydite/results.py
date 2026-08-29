import html as _html
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

# from .validation.models import ThresholdViolation
# To avoid ImportErrors until refactoring, typing usage only or import from evaluator
# However, evaluator imports might accept circular if inside methods, but this is top level.
# For now, let's redefine it or move it.
# Actually, let's try importing from evaluator if it works.
from .evaluator import ThresholdViolation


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
    memory_delta_mb: float = 0.0

    @property
    def is_success(self) -> bool:
        return self.status == ExecutionStatus.SUCCESS

    def _repr_html_(self) -> str:
        """Rich HTML representation for Jupyter notebooks."""
        # Status badge
        status_colors = {
            ExecutionStatus.SUCCESS: "#28a745",
            ExecutionStatus.FAILURE: "#dc3545",
            ExecutionStatus.PARTIAL: "#ffc107",
            ExecutionStatus.SKIPPED: "#6c757d",
            ExecutionStatus.CANCELLED: "#6c757d",
            ExecutionStatus.ERROR: "#dc3545",
        }
        status_color = status_colors.get(self.status, "#6c757d")
        status_badge = f'<span style="background-color: {status_color}; color: white; padding: 2px 6px; border-radius: 3px; font-size: 11px; font-weight: bold;">{self.status.value.upper()}</span>'

        html = [
            '<div style="font-family: system-ui, -apple-system, sans-serif; border: 1px solid #dee2e6; border-radius: 4px; padding: 12px; margin: 8px 0; background-color: #f8f9fa;">',
            f'<h4 style="margin: 0 0 8px 0; color: #212529;">Task: {_html.escape(str(self.task_name))} {status_badge}</h4>',
            '<div style="font-size: 13px;">',
            f"<strong>Records:</strong> {len(self.records)} | ",
            f"<strong>Violations:</strong> {len(self.violations)} | ",
            f"<strong>Duration:</strong> {self.duration_seconds:.2f}s",
        ]

        if self.error:
            html.append(
                f'<br><span style="color: #dc3545;"><strong>Error:</strong> {_html.escape(str(self.error))}</span>'
            )

        html.append("</div>")

        # Show violations if any
        if self.violations:
            html.append(
                '<details style="margin-top: 8px;"><summary style="cursor: pointer; font-size: 12px; font-weight: bold;">View Violations</summary>'
            )
            html.append(
                '<ul style="margin: 5px 0; padding-left: 20px; font-size: 12px;">'
            )
            for v in self.violations[:10]:  # Limit to first 10
                # Escaped like `task_name` and `error` above. A violation's
                # `column` is a column name read out of the data file and its
                # `value` can be a metric's string output, so both are outside
                # data. Unescaped, a header like `<img src=x onerror=...>`
                # executed in any notebook that displayed the result.
                html.append(
                    "<li>{} ({}): {} {} {}</li>".format(
                        _html.escape(str(v.metric)),
                        _html.escape(str(v.column or "table")),
                        _html.escape(str(v.value)),
                        _html.escape(str(v.threshold_type)),
                        _html.escape(str(v.threshold)),
                    )
                )
            if len(self.violations) > 10:
                html.append(
                    f"<li><em>... and {len(self.violations) - 10} more</em></li>"
                )
            html.append("</ul></details>")

        html.append("</div>")
        return "".join(html)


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

    def _repr_html_(self) -> str:
        """Rich HTML representation for Jupyter notebooks."""
        # Overall status badge
        status_colors = {
            ExecutionStatus.SUCCESS: "#28a745",
            ExecutionStatus.FAILURE: "#dc3545",
            ExecutionStatus.PARTIAL: "#ffc107",
            ExecutionStatus.ERROR: "#dc3545",
        }
        status_color = status_colors.get(self.status, "#6c757d")
        status_badge = f'<span style="background-color: {status_color}; color: white; padding: 3px 8px; border-radius: 3px; font-weight: bold;">{self.status.value.upper()}</span>'

        html = [
            '<div style="font-family: system-ui, -apple-system, sans-serif; border: 2px solid #dee2e6; border-radius: 6px; padding: 15px; margin: 10px 0;">',
            f'<h3 style="margin-top: 0; color: #212529;">Pipeline Run {status_badge}</h3>',
            '<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin: 15px 0; padding: 10px; background-color: #f8f9fa; border-radius: 4px;">',
            f"<div><strong>Tasks:</strong> {len(self.tasks)}</div>",
            f"<div><strong>Metrics:</strong> {self.metric_count}</div>",
            f"<div><strong>Violations:</strong> {self.violation_count}</div>",
            f"<div><strong>Duration:</strong> {self.duration_seconds:.2f}s</div>",
            "</div>",
        ]

        # Show global errors if any
        if self.global_errors:
            html.append(
                '<div style="margin: 10px 0; padding: 10px; background-color: #f8d7da; border-left: 4px solid #dc3545; border-radius: 4px;">'
            )
            html.append(
                f'<strong style="color: #721c24;">Global Errors ({len(self.global_errors)}):</strong>'
            )
            html.append('<ul style="margin: 5px 0; padding-left: 20px;">')
            for err in self.global_errors:
                # `TaskResult.error` is escaped; these were not.
                html.append(f"<li>{_html.escape(str(err))}</li>")
            html.append("</ul></div>")

        # Show task summaries
        if self.tasks:
            html.append(
                '<details open style="margin-top: 10px;"><summary style="cursor: pointer; font-weight: bold;">Task Results</summary>'
            )
            html.append('<div style="margin-top: 10px;">')
            for task in self.tasks:
                html.append(task._repr_html_())
            html.append("</div></details>")

        html.append("</div>")
        return "".join(html)
