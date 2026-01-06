"""
Dry-run execution capabilities for Quivra.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any, List, Optional

from .config import RootConfig

if TYPE_CHECKING:
    from .validation.models import ValidationIssue


class DryRunLevel(str, Enum):
    """
    Level of dryness for the run.
    """

    CONFIG = "config"  # Only parse and validate configuration
    SOURCES = "sources"  # Check existence of data sources + config validation
    PLAN = "plan"  # Resolve full execution plan (metrics, views) + sources + config


@dataclass
class DryRunConfig:
    """
    Configuration for dry-run execution.
    """

    level: DryRunLevel = DryRunLevel.PLAN
    check_source_paths: bool = True
    check_metric_resolvability: bool = True


@dataclass
class PlanStep:
    """A single step in the execution plan."""

    id: str
    description: str
    type: str  # "load", "compute", "report"
    depends_on: list[str] = field(default_factory=list)


@dataclass
class ExecutionPlan:
    """The result of a dry-run planning phase."""

    sources: list[str] = field(default_factory=list)
    tasks: list[str] = field(default_factory=list)
    metric_count: int = 0
    steps: list[PlanStep] = field(default_factory=list)
    valid: bool = True
    issues: list[Any] = field(
        default_factory=list
    )  # Any to avoid circular import issues at runtime


class DryRunExecutor:
    """
    Executes a dry run based on the configuration level.
    """

    def __init__(self, config: RootConfig, dry_run_config: DryRunConfig):
        self.config = config
        self.dry_config = dry_run_config

    def create_plan(self) -> ExecutionPlan:
        """
        Generates an execution plan without running heavy computations.
        """
        plan = ExecutionPlan()

        # 1. Config Level (Implicit in having the object, but we can re-validate)
        # Assuming config is already loaded and structurally valid Pydantic model

        # 2. Source Level
        if self.dry_config.level in (DryRunLevel.SOURCES, DryRunLevel.PLAN):
            self._plan_sources(plan)

        # 3. Plan Level (Metrics resolution)
        if self.dry_config.level == DryRunLevel.PLAN:
            self._plan_tasks(plan)

        return plan

    def _plan_sources(self, plan: ExecutionPlan):
        from .validator import validate_data_source

        for ds in self.config.data_sources:
            plan.sources.append(ds.name)

            paths = []
            for f in ds.files:
                if hasattr(f, "path"):
                    paths.append(f.path)
                elif hasattr(f, "connection_uri"):
                    paths.append(f"DB:{f.connection_uri}")

            desc = f"Load data source '{ds.name}'"
            if paths:
                desc += f" from {', '.join(paths)}"

            step_id = f"load_{ds.name}"
            plan.steps.append(
                PlanStep(
                    id=step_id,
                    description=desc,
                    type="load",
                )
            )

            if self.dry_config.check_source_paths:
                # We reuse the validator which checks partial file existence via lazy load
                schema = validate_data_source(ds, plan.issues)
                if not schema:
                    plan.valid = False

    def _plan_tasks(self, plan: ExecutionPlan):
        from .config.utils import get_all_metrics_from_task
        from .registry import get_metric_metadata
        from .validation.models import ValidationErrorCode, ValidationIssue

        for task in self.config.analysis_tasks:
            plan.tasks.append(task.name)
            source_step_id = f"load_{task.data_source_name}"

            # Resolve metrics
            metric_specs = get_all_metrics_from_task(task)
            plan.metric_count += len(metric_specs)

            # Add compute step
            plan.steps.append(
                PlanStep(
                    id=f"compute_{task.name}",
                    description=f"Run analysis task '{task.name}' ({len(metric_specs)} metrics)",
                    type="compute",
                    depends_on=[source_step_id],
                )
            )

            if self.dry_config.check_metric_resolvability:
                for metric_name, params in metric_specs:
                    try:
                        get_metric_metadata(metric_name)
                    except KeyError:
                        plan.valid = False
                        plan.issues.append(
                            ValidationIssue(
                                code=ValidationErrorCode.UNKNOWN_METRIC,
                                message=f"Unknown metric type '{metric_name}' in task '{task.name}'",
                                context={"task": task.name, "metric": metric_name},
                                suggestion="Check available metrics with `quivra list-metrics`",
                            )
                        )
