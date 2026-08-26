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
from .errors import ExitCode, OperationCancelledError, TimeoutExpiredError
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
        therefore had no guaranteed close, and quivra treats cancellation as a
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

        # Notify Start
        self.hook_manager.on_pipeline_start(cfg)

        tasks_results: list[TaskResult] = []
        global_errors: list[str] = []
        data_sources_cache: dict[str, pl.LazyFrame] = {}
        data_source_timings: dict[str, float] = {}

        # 1. Setup Resilience
        policy = cfg.degradation.model_copy()
        if self.mode == DegradationMode.STRICT:
            policy.continue_on_error = False
        elif self.mode == DegradationMode.ALLOW_PARTIAL:
            policy.continue_on_error = True

        res_exec = ResilientExecutor(policy)

        # 2. Build Data Sources
        ds_list = cfg.data_sources or []
        res_exec.total_count += len(ds_list)

        for ds_def in ds_list:
            if cancellation_token:
                cancellation_token.raise_if_cancelled()
            if timeout_ctx:
                timeout_ctx.check()

            start_ds = time.time()
            try:
                if planned_sources is not None:
                    try:
                        lf, duration = planned_sources[ds_def.name]
                    except KeyError as error:
                        detail = (
                            planned_source_errors.get(ds_def.name)
                            if planned_source_errors is not None
                            else None
                        )
                        raise RuntimeError(
                            detail
                            or f"Execution plan has no resolved source '{ds_def.name}'"
                        ) from error
                else:
                    lf = build_dataset(
                        ds_def,
                        executor=executor,
                        retry_policy=retry_policy,
                        sampling_config=sampling_config,
                        degradation_policy=policy,
                    )
                    duration = time.time() - start_ds
                data_sources_cache[ds_def.name] = lf
                data_source_timings[ds_def.name] = duration

                # Notify Data Source Loaded
                self.hook_manager.on_data_source_loaded(ds_def.name, lf, duration)

                # Print query plan if explain mode is enabled
                if self.explain:
                    try:
                        plan = lf.explain(optimized=False)
                        print(f"\n=== Logical Query Plan for '{ds_def.name}' ===")
                        print(plan)
                        print("=" * 40)
                        sys.stdout.flush()
                    except Exception as e:
                        logger.warning(
                            f"Could not generate logical explain plan for '{ds_def.name}': {e}"
                        )

                if self.explain_optimized:
                    try:
                        plan = lf.explain(optimized=True)
                        print(f"\n=== Optimized Query Plan for '{ds_def.name}' ===")
                        print(plan)
                        print("=" * 40)
                        sys.stdout.flush()
                    except Exception as e:
                        logger.warning(
                            f"Could not generate optimized explain plan for '{ds_def.name}': {e}"
                        )

                res_exec.record_result(True)
            except Exception as e:
                msg = f"Failed to build source '{ds_def.name}': {e}"
                logger.error(msg)
                global_errors.append(msg)
                try:
                    res_exec.record_result(False, e, ds_def.name)
                except Exception:
                    # Policy abort triggered
                    abort_result = RunResult(
                        status=ExecutionStatus.FAILURE,
                        tasks=[],
                        global_errors=global_errors,
                        start_time=start_time,
                        end_time=time.time(),
                    )
                    return abort_result

        # 3. Run Tasks
        task_list = cfg.analysis_tasks or []
        res_exec.total_count += len(task_list)

        for task_config in task_list:
            if cancellation_token:
                cancellation_token.raise_if_cancelled()
            if timeout_ctx:
                timeout_ctx.check()

            # Check dependency
            if task_config.data_source_name not in data_sources_cache:
                # Two different situations, previously conflated. A dataset that
                # is DEFINED but failed to load is a degradation decision, and
                # skipping is right. A dataset name that appears nowhere in the
                # config is a typo: skipping it silently meant every task could
                # be skipped and the run still exited 0, having computed nothing.
                defined_sources = {ds.name for ds in (cfg.data_sources or [])}
                if task_config.data_source_name not in defined_sources:
                    msg = (
                        f"Task '{task_config.name}' references unknown data source "
                        f"'{task_config.data_source_name}'. "
                        f"Defined data sources: {sorted(defined_sources)}."
                    )
                    logger.error(msg)
                    global_errors.append(msg)
                    tasks_results.append(
                        TaskResult(
                            task_name=task_config.name,
                            status=ExecutionStatus.FAILURE,
                            error=msg,
                        )
                    )
                    continue

                msg = f"Skipping task '{task_config.name}': DataSource '{task_config.data_source_name}' not available."
                logger.warning(msg)
                tasks_results.append(
                    TaskResult(
                        task_name=task_config.name,
                        status=ExecutionStatus.SKIPPED,
                        error=msg,
                    )
                )
                # Skipped tasks don't count towards success OR failure, separate bucket?
                # For now reducing total count so percentage logic works on attempted tasks
                res_exec.total_count -= 1
                continue

            # Notify Task Start
            self.hook_manager.on_task_start(task_config)

            try:
                task_result = self._run_single_task(
                    task_config,
                    data_sources_cache,
                    cancellation_token,
                    timeout_ctx,
                    executor,
                    on_progress,
                )
                tasks_results.append(task_result)

                if (
                    task_result.is_success
                    or task_result.status == ExecutionStatus.PARTIAL
                ):
                    self.hook_manager.on_task_success(task_config, task_result)
                else:
                    self.hook_manager.on_task_error(
                        task_config, Exception(task_result.error or "Unknown failure")
                    )

                # Consider PARTIAL as success for movement, but degradation for accounting?
                # If PARTIAL, we want to continue.
                # If STRICT mode, continue_on_error is False.
                # If PARTIAL status + STRICT mode -> record_result(False) -> Abort. Correct.
                # If PARTIAL status + PARTIAL mode -> record_result(False) -> Log & Continue. Correct.

                # Should we treat violations as hard failures? check_thresholds returns exit code THRESHOLD_VIOLATION.
                # _run_single_task sets status=FAILURE if threshold violation.
                # So violations count as failures.

                # Threshold violations are a *validation* outcome, not an
                # execution failure: the task ran fine, the data failed its
                # gate. Counting them as execution failures makes strict mode
                # abort the run on the tool's own normal output - so a config
                # with a violated threshold reported METRIC_ERROR instead of
                # THRESHOLD_VIOLATION. The final exit code is still derived
                # from the violations themselves further down.
                has_metric_errors = any(is_error_record(r) for r in task_result.records)
                executed_ok = (
                    task_result.is_success
                    or task_result.status == ExecutionStatus.PARTIAL
                    or (bool(task_result.violations) and not has_metric_errors)
                )
                res_exec.record_result(
                    executed_ok,
                    task_result.error,
                    task_config.name,
                )
            except Exception as e:
                # Catch Abort or Unexpected Error.
                # In STRICT mode ResilientExecutor._handle_failure re-raises the
                # *original* error rather than a RuntimeError("Aborting: ..."),
                # so matching on the message alone missed it and fell through to
                # the generic handler below - which appended a SECOND TaskResult
                # for a task already recorded, duplicating its error row in the
                # results. Treat "already recorded" as the reliable signal.
                # A timeout or cancellation ends the run and must reach the CLI
                # to be mapped to exit 8 or 9. Recorded as a task failure it
                # became exit 4 with "Pipeline completed with metric execution
                # errors" - the wrong code and the wrong story.
                if isinstance(e, TimeoutExpiredError | OperationCancelledError):
                    raise

                already_recorded = any(
                    t.task_name == task_config.name for t in tasks_results
                )
                is_abort = (
                    isinstance(e, RuntimeError) and "Aborting" in str(e)
                ) or already_recorded
                if is_abort:
                    abort_result = RunResult(
                        status=ExecutionStatus.FAILURE,
                        tasks=tasks_results,
                        global_errors=global_errors,
                        start_time=start_time,
                        end_time=time.time(),
                    )
                    return abort_result

                # Unexpected error during execution (that wasn't caught in _run_single_task)
                # _run_single_task catches most, so this is rare.
                # Or if record_result raised a different exception?
                tasks_results.append(
                    TaskResult(
                        task_name=task_config.name,
                        status=ExecutionStatus.ERROR,
                        error=str(e),
                    )
                )
                try:
                    res_exec.record_result(False, e, task_config.name)
                except Exception:
                    return RunResult(
                        status=ExecutionStatus.FAILURE,
                        tasks=tasks_results,
                        global_errors=global_errors,
                        start_time=start_time,
                        end_time=time.time(),
                    )

        # 4. Run hierarchical document checks. These use the same TaskResult
        # and violation contracts as tabular analysis, so output targets,
        # history, hooks at pipeline end, and exit policy need no second result
        # shape.
        document_tasks = getattr(cfg, "document", None) or []
        res_exec.total_count += len(document_tasks)
        for document_task in document_tasks:
            if cancellation_token:
                cancellation_token.raise_if_cancelled()
            if timeout_ctx:
                timeout_ctx.check()

            try:
                task_result = validate_document(document_task)
                tasks_results.append(task_result)
                # A failed assertion is a validation outcome, exactly like a
                # threshold violation: execution succeeded and strict
                # degradation must not turn it into a metric/runtime error.
                res_exec.record_result(True, task_result.error, document_task.name)
            except Exception as exc:
                logger.error("Document task '%s' failed: %s", document_task.name, exc)
                tasks_results.append(
                    TaskResult(
                        task_name=document_task.name,
                        status=ExecutionStatus.ERROR,
                        error=str(exc),
                    )
                )
                try:
                    res_exec.record_result(False, exc, document_task.name)
                except Exception:
                    return RunResult(
                        status=ExecutionStatus.FAILURE,
                        tasks=tasks_results,
                        global_errors=global_errors,
                        start_time=start_time,
                        end_time=time.time(),
                    )

        # Determine final status
        overall_status = ExecutionStatus.SUCCESS
        has_failures = global_errors or any(
            not t.is_success and t.status != ExecutionStatus.SKIPPED
            for t in tasks_results
        )

        if has_failures:
            overall_status = ExecutionStatus.PARTIAL
            # If everything failed?
            # Rough check:
            if res_exec.success_count == 0 and res_exec.failure_count > 0:
                overall_status = ExecutionStatus.FAILURE

        if self.profile_timing:
            self._print_timing_summary(data_source_timings, tasks_results)

        run_result = RunResult(
            status=overall_status,
            tasks=tasks_results,
            global_errors=global_errors,
            start_time=start_time,
            end_time=time.time(),
        )

        return run_result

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
            from quivra.scopes.strategies import get_scope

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

        except (TimeoutExpiredError, OperationCancelledError):
            # A timeout or a cancellation ends the *run*; it is not this task
            # failing. Swallowing it into a TaskResult made the pipeline report
            # exit 4 (METRIC_ERROR) for a run that timed out, which is what
            # finding 439 fixed once already at the exit-code table. Measured:
            # a single-task config under `--timeout 1` exited 4 with "Pipeline
            # completed with metric execution errors" and no mention of time.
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
