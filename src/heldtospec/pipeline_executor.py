import sys
import time
from collections.abc import Mapping
from concurrent.futures import Executor
from contextlib import nullcontext
from typing import Any, Callable

import polars as pl
from rich.console import Console
from rich.table import Table

from .api import ValidationResult
from .cancellation import CancellationToken
from .config import AnalysisTask, RootConfig
from .dag import build_dataset
from .document import validate_document
from .errors import (
    ConfigError,
    ExitCode,
    OperationCancelledError,
    TimeoutExpiredError,
)
from .evaluator import (
    is_error_record,
    run_analysis_task,
)
from .hooks import HookManager
from .hooks.base import PipelineHook
from .log import logger
from .output.processing import results_to_dataframe
from .progress import ProgressCallback
from .resilience import ResilientExecutor
from .resources import get_current_memory_usage
from .results import DegradationMode, ExecutionStatus, RunResult, TaskResult
from .retry import RetryPolicy
from .sampling import SamplingConfig
from .timeout import TimeoutContext


def _canonical_hook_result(cfg: RootConfig, result: RunResult) -> ValidationResult:
    """Adapt a direct executor run to the public terminal-hook contract.

    The CLI runner defers this notification until it has added baseline,
    history, and streaming outcomes. Direct ``PipelineExecutor`` users still
    receive a terminal event, but hooks never have to understand ``RunResult``.
    """
    task_sources = {
        task.name: task.data_source_name for task in (cfg.analysis_tasks or [])
    }
    document_tasks = getattr(cfg, "document", None) or []
    task_sources.update({task.name: task.source for task in document_tasks})
    records: list[dict[str, Any]] = []
    violations: list[Any] = []
    for task in result.tasks:
        for raw_record in task.records:
            record = dict(raw_record)
            record["task_name"] = task.task_name
            record["dataset"] = task_sources.get(task.task_name, record.get("dataset"))
            records.append(record)
        violations.extend(task.violations)
        has_metric_errors = any(is_error_record(record) for record in task.records)
        if task.error and (not task.records or has_metric_errors):
            records.append(
                {
                    "task_name": task.task_name,
                    "dataset": task_sources.get(task.task_name),
                    "metric": (
                        "TASK_EXECUTION_ERROR"
                        if has_metric_errors
                        else "DATASOURCE_ERROR"
                    ),
                    "value": task.error,
                    "error": task.error,
                }
            )

    exit_code = ExitCode.SUCCESS
    if result.status == ExecutionStatus.FAILURE:
        exit_code = ExitCode.METRIC_ERROR
    elif result.status == ExecutionStatus.PARTIAL:
        exit_code = ExitCode.PARTIAL_SUCCESS
    if result.global_errors and exit_code != ExitCode.PARTIAL_SUCCESS:
        exit_code = ExitCode.DATA_ERROR
    if violations and not any(is_error_record(record) for record in records):
        exit_code = ExitCode.THRESHOLD_VIOLATION

    return ValidationResult.from_pipeline(
        results_to_dataframe(records),
        exit_code,
        violations,
        # A few low-level executor tests intentionally supply a spec'd
        # MagicMock. It is useful as execution scaffolding but is not a
        # resolved configuration and cannot have a stable identity.
        config=cfg if type(cfg) is RootConfig else None,
        metadata={
            "duration_seconds": max(0.0, result.end_time - result.start_time),
            "config_only": False,
        },
        task_outcomes=[
            {
                "name": task.task_name,
                "status": task.status.value,
                "record_count": len(task.records),
                "violation_count": len(task.violations),
                "duration_seconds": task.duration_seconds,
                "error": task.error,
            }
            for task in result.tasks
        ],
    )


class PipelineExecutor:
    """Executes a pipeline based on the provided configuration and degradation mode."""

    def __init__(
        self,
        mode: DegradationMode = DegradationMode.ALLOW_PARTIAL,
        explain: bool = False,
        explain_optimized: bool = False,
        streaming: bool = False,
        profile_timing: bool = False,
        batch_metrics: bool = True,
        defer_terminal_hooks: bool = False,
        planned_hooks: Mapping[str, type[PipelineHook]] | None = None,
    ) -> None:
        self.mode = mode
        self.explain = explain
        self.explain_optimized = explain_optimized
        self.streaming = streaming
        self.profile_timing = profile_timing
        self.batch_metrics = batch_metrics
        self.defer_terminal_hooks = defer_terminal_hooks
        self.hook_manager = HookManager(planned_plugins=planned_hooks)

    def execute(self, cfg: RootConfig, *args: Any, **kwargs: Any) -> RunResult:
        """Run the pipeline, guaranteeing hooks see an end for every start.

        `on_pipeline_start` fired at the top of the run and `on_pipeline_end` at
        the bottom, with no `finally` between them. `HookManager` catches
        `Exception` per hook - correctly, since swallowing `KeyboardInterrupt`
        would make Ctrl-C useless - so a `BaseException` propagated straight out
        and the end event never arrived:

            no failure                     -> ['start', 'task_start', 'end']
            hook raises ValueError         -> ['start', 'task_start', 'end']
            hook raises KeyboardInterrupt  -> ['start', 'task_start']

        A hook that opens a span, a file or a connection in `on_pipeline_start`
        therefore had no guaranteed close, and heldtospec treats cancellation as a
        first-class path elsewhere (`cancellation.py`, `cli/signals.py`), so
        this is the expected way for a long run to end, not an exotic one.

        The cancellation paths inside already build an abort `RunResult` and
        fire the end event themselves; `end_notified` keeps this from being a
        second one.
        """
        # Most built-in metrics call LazyFrame.collect() themselves. Merely
        # passing a `streaming` kwarg to metrics that happened to accept one
        # left the CLI's --streaming flag ineffective for the built-ins. Polars
        # engine affinity applies to every collect() in this scoped run and is
        # restored afterwards, which also keeps library callers isolated.
        config_factory: Callable[..., pl.Config] = pl.Config
        engine_context = (
            config_factory(engine_affinity="streaming", apply_on_context_enter=True)
            if self.streaming
            else nullcontext()
        )

        with engine_context:
            started = time.time()
            try:
                result = self._execute(cfg, *args, **kwargs)
                if not self.defer_terminal_hooks and not self.hook_manager.end_notified:
                    self.hook_manager.on_pipeline_end(
                        _canonical_hook_result(cfg, result)
                    )
                return result
            except BaseException as exc:
                if not self.hook_manager.end_notified:
                    self.hook_manager.on_pipeline_end(
                        ValidationResult.from_pipeline(
                            pl.DataFrame(),
                            ExitCode.UNEXPECTED_ERROR,
                            config=cfg if type(cfg) is RootConfig else None,
                            metadata={
                                "duration_seconds": time.time() - started,
                                "config_only": False,
                            },
                            task_outcomes=[
                                {
                                    "name": "__pipeline__",
                                    "status": "error",
                                    "record_count": 0,
                                    "violation_count": 0,
                                    "duration_seconds": time.time() - started,
                                    "error": f"{type(exc).__name__}: {exc}",
                                }
                            ],
                        )
                    )
                raise

    def _execute(
        self,
        cfg: RootConfig,
        cancellation_token: CancellationToken | None = None,
        timeout_ctx: TimeoutContext | None = None,
        executor: Executor | None = None,
        retry_policy: RetryPolicy | None = None,
        sampling_config: SamplingConfig | None = None,
        on_progress: ProgressCallback | None = None,
        planned_sources: Mapping[str, tuple[pl.LazyFrame, float]] | None = None,
        planned_source_errors: Mapping[str, str] | None = None,
    ) -> RunResult:
        start_time = time.time()
        self.hook_manager.on_pipeline_start(cfg)
        tasks_results: list[TaskResult] = []
        global_errors: list[str] = []
        data_sources_cache: dict[str, pl.LazyFrame] = {}
        data_source_timings: dict[str, float] = {}

        policy = cfg.degradation.model_copy()
        if self.mode == DegradationMode.STRICT:
            policy.continue_on_error = False
        elif self.mode == DegradationMode.ALLOW_PARTIAL:
            policy.continue_on_error = True
        resilient_executor = ResilientExecutor(policy)

        aborted = self._build_sources(
            cfg,
            resilient_executor,
            data_sources_cache,
            data_source_timings,
            global_errors,
            start_time,
            cancellation_token,
            timeout_ctx,
            executor,
            retry_policy,
            sampling_config,
            planned_sources,
            planned_source_errors,
        )
        if aborted is not None:
            return aborted

        aborted = self._run_analysis_tasks(
            cfg,
            resilient_executor,
            data_sources_cache,
            tasks_results,
            global_errors,
            start_time,
            cancellation_token,
            timeout_ctx,
            executor,
            on_progress,
        )
        if aborted is not None:
            return aborted

        aborted = self._run_document_tasks(
            cfg,
            resilient_executor,
            tasks_results,
            global_errors,
            start_time,
            cancellation_token,
            timeout_ctx,
        )
        if aborted is not None:
            return aborted

        if self.profile_timing:
            self._print_timing_summary(data_source_timings, tasks_results)
        return RunResult(
            status=self._overall_status(
                resilient_executor, tasks_results, global_errors
            ),
            tasks=tasks_results,
            global_errors=global_errors,
            start_time=start_time,
            end_time=time.time(),
        )

    @staticmethod
    def _check_runtime_limits(
        cancellation_token: CancellationToken | None,
        timeout_ctx: TimeoutContext | None,
    ) -> None:
        if cancellation_token:
            cancellation_token.raise_if_cancelled()
        if timeout_ctx:
            timeout_ctx.check()

    @staticmethod
    def _abort_result(
        tasks: list[TaskResult], global_errors: list[str], start_time: float
    ) -> RunResult:
        return RunResult(
            status=ExecutionStatus.FAILURE,
            tasks=tasks,
            global_errors=global_errors,
            start_time=start_time,
            end_time=time.time(),
        )

    def _print_query_plans(self, name: str, frame: pl.LazyFrame) -> None:
        for enabled, optimized, label in (
            (self.explain, False, "Logical"),
            (self.explain_optimized, True, "Optimized"),
        ):
            if not enabled:
                continue
            try:
                plan = frame.explain(optimized=optimized)
                print(f"\n=== {label} Query Plan for '{name}' ===")
                print(plan)
                print("=" * 40)
                sys.stdout.flush()
            except Exception as error:
                logger.warning(
                    "Could not generate %s explain plan for '%s': %s",
                    label.lower(),
                    name,
                    error,
                )

    def _build_sources(
        self,
        cfg: RootConfig,
        resilient_executor: ResilientExecutor,
        cache: dict[str, pl.LazyFrame],
        timings: dict[str, float],
        global_errors: list[str],
        start_time: float,
        cancellation_token: CancellationToken | None,
        timeout_ctx: TimeoutContext | None,
        executor: Executor | None,
        retry_policy: RetryPolicy | None,
        sampling_config: SamplingConfig | None,
        planned_sources: Mapping[str, tuple[pl.LazyFrame, float]] | None,
        planned_source_errors: Mapping[str, str] | None,
    ) -> RunResult | None:
        sources = cfg.data_sources or []
        resilient_executor.total_count += len(sources)
        for source in sources:
            self._check_runtime_limits(cancellation_token, timeout_ctx)
            started = time.time()
            try:
                if planned_sources is None:
                    frame = build_dataset(
                        source,
                        executor=executor,
                        retry_policy=retry_policy,
                        sampling_config=sampling_config,
                        degradation_policy=resilient_executor.policy,
                    )
                    duration = time.time() - started
                else:
                    try:
                        frame, duration = planned_sources[source.name]
                    except KeyError as error:
                        detail = (
                            planned_source_errors.get(source.name)
                            if planned_source_errors is not None
                            else None
                        )
                        raise RuntimeError(
                            detail
                            or f"Execution plan has no resolved source '{source.name}'"
                        ) from error
                cache[source.name] = frame
                timings[source.name] = duration
                self.hook_manager.on_data_source_loaded(source.name, frame, duration)
                self._print_query_plans(source.name, frame)
                resilient_executor.record_result(True)
            except Exception as error:
                message = f"Failed to build source '{source.name}': {error}"
                logger.error(message)
                global_errors.append(message)
                try:
                    resilient_executor.record_result(False, error, source.name)
                except Exception:
                    return self._abort_result([], global_errors, start_time)
        return None

    def _unavailable_source_result(
        self,
        task: AnalysisTask,
        cfg: RootConfig,
        resilient_executor: ResilientExecutor,
        global_errors: list[str],
    ) -> TaskResult:
        defined_sources = {source.name for source in (cfg.data_sources or [])}
        if task.data_source_name not in defined_sources:
            message = (
                f"Task '{task.name}' references unknown data source "
                f"'{task.data_source_name}'. Defined data sources: "
                f"{sorted(defined_sources)}."
            )
            logger.error(message)
            global_errors.append(message)
            return TaskResult(
                task_name=task.name,
                status=ExecutionStatus.FAILURE,
                error=message,
            )
        message = (
            f"Skipping task '{task.name}': DataSource "
            f"'{task.data_source_name}' not available."
        )
        logger.warning(message)
        resilient_executor.total_count -= 1
        return TaskResult(
            task_name=task.name,
            status=ExecutionStatus.SKIPPED,
            error=message,
        )

    def _record_task_result(
        self,
        task: AnalysisTask,
        result: TaskResult,
        resilient_executor: ResilientExecutor,
    ) -> None:
        if result.is_success or result.status == ExecutionStatus.PARTIAL:
            self.hook_manager.on_task_success(task, result)
        else:
            self.hook_manager.on_task_error(
                task, Exception(result.error or "Unknown failure")
            )
        has_metric_errors = any(is_error_record(row) for row in result.records)
        executed_ok = (
            result.is_success
            or result.status == ExecutionStatus.PARTIAL
            or (bool(result.violations) and not has_metric_errors)
        )
        resilient_executor.record_result(executed_ok, result.error, task.name)

    def _run_analysis_tasks(
        self,
        cfg: RootConfig,
        resilient_executor: ResilientExecutor,
        cache: dict[str, pl.LazyFrame],
        results: list[TaskResult],
        global_errors: list[str],
        start_time: float,
        cancellation_token: CancellationToken | None,
        timeout_ctx: TimeoutContext | None,
        executor: Executor | None,
        on_progress: ProgressCallback | None,
    ) -> RunResult | None:
        tasks = cfg.analysis_tasks or []
        resilient_executor.total_count += len(tasks)
        for task in tasks:
            self._check_runtime_limits(cancellation_token, timeout_ctx)
            if task.data_source_name not in cache:
                results.append(
                    self._unavailable_source_result(
                        task, cfg, resilient_executor, global_errors
                    )
                )
                continue

            self.hook_manager.on_task_start(task)
            try:
                result = self._run_single_task(
                    task,
                    cache,
                    cancellation_token,
                    timeout_ctx,
                    executor,
                    on_progress,
                )
                results.append(result)
                self._record_task_result(task, result, resilient_executor)
            except (TimeoutExpiredError, OperationCancelledError, ConfigError):
                # ConfigError joins these for the reason given at the other
                # handler below: it ends the run rather than describing a task
                # that failed on its data.
                raise
            except Exception as error:
                already_recorded = any(item.task_name == task.name for item in results)
                is_abort = (
                    isinstance(error, RuntimeError) and "Aborting" in str(error)
                ) or already_recorded
                if is_abort:
                    return self._abort_result(results, global_errors, start_time)
                results.append(
                    TaskResult(
                        task_name=task.name,
                        status=ExecutionStatus.ERROR,
                        error=str(error),
                    )
                )
                try:
                    resilient_executor.record_result(False, error, task.name)
                except Exception:
                    return self._abort_result(results, global_errors, start_time)
        return None

    def _run_document_tasks(
        self,
        cfg: RootConfig,
        resilient_executor: ResilientExecutor,
        results: list[TaskResult],
        global_errors: list[str],
        start_time: float,
        cancellation_token: CancellationToken | None,
        timeout_ctx: TimeoutContext | None,
    ) -> RunResult | None:
        document_tasks = getattr(cfg, "document", None) or []
        resilient_executor.total_count += len(document_tasks)
        for task in document_tasks:
            self._check_runtime_limits(cancellation_token, timeout_ctx)
            try:
                result = validate_document(task)
                results.append(result)
                resilient_executor.record_result(True, result.error, task.name)
            except Exception as error:
                logger.error("Document task '%s' failed: %s", task.name, error)
                results.append(
                    TaskResult(
                        task_name=task.name,
                        status=ExecutionStatus.ERROR,
                        error=str(error),
                    )
                )
                try:
                    resilient_executor.record_result(False, error, task.name)
                except Exception:
                    return self._abort_result(results, global_errors, start_time)
        return None

    @staticmethod
    def _overall_status(
        resilient_executor: ResilientExecutor,
        tasks: list[TaskResult],
        global_errors: list[str],
    ) -> ExecutionStatus:
        has_failures = global_errors or any(
            not task.is_success and task.status != ExecutionStatus.SKIPPED
            for task in tasks
        )
        if not has_failures:
            return ExecutionStatus.SUCCESS
        if (
            resilient_executor.success_count == 0
            and resilient_executor.failure_count > 0
        ):
            return ExecutionStatus.FAILURE
        return ExecutionStatus.PARTIAL

    def _run_single_task(
        self,
        task_config: AnalysisTask,
        data_sources_cache: dict[str, pl.LazyFrame],
        cancellation_token: CancellationToken | None,
        timeout_ctx: TimeoutContext | None,
        executor: Executor | None,
        on_progress: ProgressCallback | None,
    ) -> TaskResult:
        dataset = data_sources_cache[task_config.data_source_name]
        start = time.time()
        start_mem = get_current_memory_usage()

        try:
            # Create scope iterator from the scope strategy
            from heldtospec.scopes.strategies import get_scope

            scope_strategy = get_scope(task_config.scope)
            avail_cols = dataset.collect_schema().names()
            scope_opts = scope_strategy.get_validated_options(task_config, avail_cols)
            scope_iterator = scope_strategy.generate_slices(
                dataset, task_config, scope_opts
            )

            # run_analysis_task returns list of dicts + exit code + violations
            raw_results, exit_code, violations = run_analysis_task(
                task_config,
                dataset,
                scope_iterator,
                data_sources_cache=data_sources_cache,
                cancellation_token=cancellation_token,
                timeout_ctx=timeout_ctx,
                executor=executor,
                on_progress=on_progress,
                streaming=self.streaming,  # Propagate streaming flag
                batch_metrics=self.batch_metrics,
            )

            end_mem = get_current_memory_usage()
            mem_delta_mb = (end_mem - start_mem) / (1024 * 1024)

            status = ExecutionStatus.SUCCESS
            error_msg = None

            if exit_code == ExitCode.METRIC_ERROR:
                # Some metrics failed
                # If we have some successes, it could be PARTIAL
                # But currently evaluator sets METRIC_ERROR if ANY error.
                # Let's count successes vs errors
                success_count = sum(1 for r in raw_results if not is_error_record(r))
                error_count = len(raw_results) - success_count

                if error_count == 0:
                    # The pipeline-level exit code says METRIC_ERROR, but none of
                    # *this* task's rows are errors - another task failed. Marking
                    # this one FAILURE produced the self-contradictory log line
                    # "Task completed with 0 metric errors".
                    status = ExecutionStatus.SUCCESS
                    error_msg = None
                elif success_count > 0:
                    status = ExecutionStatus.PARTIAL
                    error_msg = f"Task completed with {error_count} metric errors"
                else:
                    status = ExecutionStatus.FAILURE
                    error_msg = f"Task completed with {error_count} metric errors"
            elif exit_code == ExitCode.THRESHOLD_VIOLATION:
                # Violations are technically 'success' in execution, but 'failure' in validation
                # TaskResult status usually reflects execution health.
                # But if we treat violations as failures:
                status = ExecutionStatus.FAILURE
                error_msg = f"Threshold violations found: {len(violations)}"
            elif exit_code != ExitCode.SUCCESS:
                status = ExecutionStatus.FAILURE
                error_msg = f"Task failed with exit code {exit_code}"

            return TaskResult(
                task_name=task_config.name,
                status=status,
                records=raw_results,
                violations=violations,
                error=error_msg,
                duration_seconds=time.time() - start,
                memory_delta_mb=mem_delta_mb,
            )

        except (TimeoutExpiredError, OperationCancelledError, ConfigError):
            # A timeout or a cancellation ends the *run*; it is not this task
            # failing. Swallowing it into a TaskResult made the pipeline report
            # exit 4 (METRIC_ERROR) for a run that timed out, which is what
            # finding 439 fixed once already at the exit-code table. Measured:
            # a single-task config under `--timeout 1` exited 4 with "Pipeline
            # completed with metric execution errors" and no mention of time.
            #
            # A ConfigError is the same kind of thing by the same argument. It
            # is raised where the configuration meets the data -- `windowed`
            # finding its `timestamp_col` is a String, say -- and it is not the
            # metric failing. Swallowed, it exited 4 (METRIC_ERROR) while the
            # identical exception raised at load time exits 1 (CONFIG_ERROR):
            # one exception class, two exit codes, decided by how far the run
            # had got. Nor is there anything to degrade towards: a wrong config
            # is just as wrong on the next task.
            raise
        except Exception as e:
            logger.error(f"Error running task '{task_config.name}': {e}", exc_info=True)
            end_mem = get_current_memory_usage()
            mem_delta_mb = (end_mem - start_mem) / (1024 * 1024)
            return TaskResult(
                task_name=task_config.name,
                status=ExecutionStatus.FAILURE,
                error=str(e),
                duration_seconds=time.time() - start,
                memory_delta_mb=mem_delta_mb,
            )

    def _print_timing_summary(
        self,
        data_source_timings: dict[str, float],
        tasks_results: list[TaskResult],
    ) -> None:
        console = Console()

        # Data Source Table
        ds_table = Table(title="Data Source Setup Timing")
        ds_table.add_column("Source Name", style="cyan")
        ds_table.add_column("Time (s)", justify="right", style="green")

        for name, duration in data_source_timings.items():
            ds_table.add_row(name, f"{duration:.3f}")

        console.print(ds_table)
        console.print()

        # Task Table
        task_table = Table(title="Task Execution Timing")
        task_table.add_column("Task Name", style="magenta")
        task_table.add_column("Status", style="yellow")
        task_table.add_column("Time (s)", justify="right", style="green")
        task_table.add_column("Mem Delta (MB)", justify="right", style="cyan")

        for task in tasks_results:
            status_style = "green" if task.is_success else "red"
            task_table.add_row(
                task.task_name,
                f"[{status_style}]{task.status.value}[/]",
                f"{task.duration_seconds:.3f}",
                f"{task.memory_delta_mb:.2f}",
            )

        console.print(task_table)
