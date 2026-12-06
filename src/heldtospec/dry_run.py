"""
Dry-run execution capabilities for HeldToSpec.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any

from .config import RootConfig
from .errors import ConfigError
from .log import logger
from .redaction import redact_text

if TYPE_CHECKING:
    pass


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
class PlanDiagnostic:
    """Human-facing dry-run diagnostics, never an executable runtime plan.

    The sole executable plan is the immutable ``heldtospec.planning.ExecutionPlan``.
    This mutable accumulator exists so a dry run can collect several independent
    configuration issues before producing ``ConfigValidationReport``.
    """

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
        #: Filled in by `_plan_sources`; empty when sources are not read.
        self._schemas: dict[str, Any] = {}

    def create_plan(self) -> PlanDiagnostic:
        """
        Generates an execution plan without running heavy computations.
        """
        plan = PlanDiagnostic()

        # 1. Config level, shared with `--validate-config` and `doctor -c`.
        #
        # This used to be skipped -- "implicit in having the object", on the
        # reasoning that a loaded RootConfig is structurally valid. Pydantic
        # validates the *shape*, not whether the names in it resolve, so
        # `--plan` reported success for configs that could not run at all. A
        # task naming a scope that does not exist planned cleanly and exited
        # 0, while the run it was previewing exited 1 and
        # `--validate-config` caught it. A preview that says "fine" about a
        # config which immediately fails is worse than no preview.
        #
        # Sharing the check rather than adding a third copy is the point: the
        # question "can this config run?" had three implementations and they
        # disagreed.
        self._collect_config_issues(plan)

        # 2. Source Level
        if self.dry_config.level in (DryRunLevel.SOURCES, DryRunLevel.PLAN):
            self._plan_sources(plan)

        # 3. Plan Level (Metrics resolution)
        if self.dry_config.level == DryRunLevel.PLAN:
            self._plan_tasks(plan)

        if self.dry_config.level in (DryRunLevel.SOURCES, DryRunLevel.PLAN):
            self._plan_documents(plan)

        # After sources, which is where the schemas come from.
        self._validate_tasks_against_schemas(plan)

        return plan

    def _validate_tasks_against_schemas(self, plan: PlanDiagnostic) -> None:
        """Check task column references against the schemas the sources reported.

        A task naming a column that does not exist planned cleanly and then
        failed at run time, because the shared config check runs without
        schemas by design -- `--validate-config` says it does not read data
        files, and keeps that promise. `--plan` does read them, so this is the
        half of the question it can answer and the other cannot.
        """
        if not self._schemas:
            return

        from .validator import validate_analysis_task

        names = [source.name for source in self.config.data_sources]
        for task in self.config.analysis_tasks:
            before = len(plan.issues)
            validate_analysis_task(task, self._schemas, names, plan.issues)
            if len(plan.issues) > before:
                plan.valid = False
            else:
                self._validate_scope_options(task, plan)

    def _validate_scope_options(self, task: Any, plan: PlanDiagnostic) -> None:
        """Ask the scope whether its own options name columns that exist.

        Every scope implements `validate_options_against_schema`, and
        `build_execution_plan` already calls it -- but only when sources were
        inspected, which the shared config check deliberately does not do. So
        `scope_options: {column_range: "nope,also_nope"}` passed both previews
        and failed the run.

        Nothing new is declared here. The per-scope knowledge of which options
        name columns already exists as that method; this just asks the
        question at a point where the answer is available.
        """
        from .scopes.strategies import get_scope
        from .validation.codes import ValidationErrorCode
        from .validation.models import ValidationIssue

        schema = self._schemas.get(task.data_source_name)
        if schema is None:
            return

        try:
            scope = get_scope(task.scope)
            scope.get_validated_options(task, list(schema.names()))
        except ConfigError as error:
            plan.issues.append(
                ValidationIssue(
                    code=ValidationErrorCode.CONFIG_INVALID,
                    message=f"Task '{task.name}': {error}",
                )
            )
            plan.valid = False
        except Exception as error:  # pragma: no cover - defensive
            # A scope raising something other than ConfigError is not a verdict
            # about the config; let the run report it rather than guessing here.
            logger.debug(
                "Scope option pre-check for '%s' was inconclusive: %s",
                task.name,
                error,
            )

    def _collect_config_issues(self, plan: PlanDiagnostic) -> None:
        """Apply the shared config checks, so a plan cannot pass what a run fails."""
        from .validator import collect_config_issues

        for issue in collect_config_issues(self.config):
            plan.issues.append(issue)
            if getattr(issue, "severity", "error") != "warning":
                plan.valid = False

    def _plan_sources(self, plan: PlanDiagnostic) -> None:
        from .validator import validate_data_source

        for ds in self.config.data_sources:
            plan.sources.append(ds.name)

            paths = []
            for f in ds.files:
                if hasattr(f, "path"):
                    # A remote path can carry credentials too
                    # (`https://user:pass@host/data.csv`).
                    paths.append(redact_text(f.path))
                elif hasattr(f, "connection_uri"):
                    # The plan is printed to a terminal and pasted into bug
                    # reports; a connection URI carries its password inline.
                    # `redact_text` masks the password and keeps the host, so
                    # the step stays diagnosable.
                    paths.append(f"DB:{redact_text(f.connection_uri)}")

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
                else:
                    # Kept so the task pass below can check column names.
                    # `--validate-config` cannot: it documents that it
                    # does not read data files, so it validates tasks
                    # against an empty schema map. `--plan` already reads
                    # enough to know the columns, and was discarding it.
                    self._schemas[ds.name] = schema

    def _plan_tasks(self, plan: PlanDiagnostic) -> None:
        from .config.utils import get_all_metrics_from_task
        from .registry import get_metric_metadata
        from .validation.models import ValidationErrorCode, ValidationIssue

        known_sources = {ds.name for ds in self.config.data_sources}

        for task in self.config.analysis_tasks:
            plan.tasks.append(task.name)
            source_step_id = f"load_{task.data_source_name}"

            # A task pointing at a data source that isn't defined can never run,
            # yet the plan was reported valid and the compute step was given a
            # dangling `depends_on` referencing a load step that does not exist.
            if task.data_source_name not in known_sources:
                plan.valid = False
                plan.issues.append(
                    ValidationIssue(
                        code=ValidationErrorCode.UNKNOWN_SOURCE,
                        message=(
                            f"Task '{task.name}' references unknown data source "
                            f"'{task.data_source_name}'"
                        ),
                        context={
                            "task": task.name,
                            "dataset": task.data_source_name,
                        },
                        suggestion=(
                            f"Known data sources: {sorted(known_sources)}"
                            if known_sources
                            else "No data sources are defined in this config."
                        ),
                    )
                )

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
                for metric_name, _ in metric_specs:
                    try:
                        get_metric_metadata(metric_name)
                    except (ConfigError, KeyError):
                        # get_metric_metadata raises ConfigError, not KeyError,
                        # so this never caught anything: the first unknown metric
                        # aborted the whole dry run instead of being collected.
                        # The point of --plan is to report every problem at once.
                        plan.valid = False
                        plan.issues.append(
                            ValidationIssue(
                                code=ValidationErrorCode.UNKNOWN_METRIC,
                                message=f"Unknown metric type '{metric_name}' in task '{task.name}'",
                                context={"task": task.name, "metric": metric_name},
                                suggestion="Check available metrics with `heldtospec --list-metrics`",
                            )
                        )

    def _plan_documents(self, plan: PlanDiagnostic) -> None:
        from .document import _parse_json_path, load_document
        from .validation.models import ValidationErrorCode, ValidationIssue

        for task in self.config.document:
            plan.sources.append(task.source)
            plan.tasks.append(task.name)
            plan.metric_count += len(task.checks)
            load_step = f"load_document_{task.name}"
            plan.steps.append(
                PlanStep(
                    id=load_step,
                    description=f"Load document '{task.source}'",
                    type="load",
                )
            )
            plan.steps.append(
                PlanStep(
                    id=f"compute_document_{task.name}",
                    description=(
                        f"Run document task '{task.name}' ({len(task.checks)} checks)"
                    ),
                    type="compute",
                    depends_on=[load_step],
                )
            )

            try:
                for check in task.checks:
                    _parse_json_path(check.path)
                if self.dry_config.check_source_paths:
                    load_document(task.source)
            except Exception as exc:
                plan.valid = False
                plan.issues.append(
                    ValidationIssue(
                        code=ValidationErrorCode.CONFIG_INVALID,
                        message=f"Document task '{task.name}' is invalid: {exc}",
                        context={"task": task.name, "source": task.source},
                        suggestion=(
                            "Use a readable .json, .yaml, .yml, or .toml source "
                            "and a supported path selector."
                        ),
                    )
                )
