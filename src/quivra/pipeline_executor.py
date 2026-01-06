import time
from concurrent.futures import Executor
from typing import Any, Optional

import polars as pl

from .cancellation import CancellationToken
from .config import AnalysisTask, RootConfig
from .dag import build_dataset
from .errors import ConfigError, ExitCode, QuivraError
from .evaluator import ThresholdViolation, run_analysis_task
from .log import logger
from .results import DegradationMode, ExecutionStatus, RunResult, TaskResult
from .retry import RetryPolicy
from .sampling import SamplingConfig
from .timeout import TimeoutContext


class PipelineExecutor:
    """Executes a pipeline based on the provided configuration and degradation mode."""

    def __init__(self, mode: DegradationMode = DegradationMode.ALLOW_PARTIAL):
        self.mode = mode

    def execute(
        self,
        cfg: RootConfig,
        cancellation_token: CancellationToken | None = None,
        timeout_ctx: TimeoutContext | None = None,
        executor: Executor | None = None,
        retry_policy: RetryPolicy | None = None,
        sampling_config: SamplingConfig | None = None,
    ) -> RunResult:
        start_time = time.time()
        tasks_results: list[TaskResult] = []
        global_errors: list[str] = []
        data_sources_cache: dict[str, pl.LazyFrame] = {}
        overall_status = ExecutionStatus.SUCCESS

        # 1. Build Data Sources
        # If strict mode, any DS failure stops execution.
        # If partial, we log error and continue (tasks using this DS will be skipped).
        for ds_def in cfg.data_sources or []:
            if cancellation_token:
                cancellation_token.raise_if_cancelled()
            if timeout_ctx:
                timeout_ctx.check()

            try:
                data_sources_cache[ds_def.name] = build_dataset(
                    ds_def,
                    executor=executor,
                    retry_policy=retry_policy,
                    sampling_config=sampling_config,
                )
            except Exception as e:
                msg = f"Failed to build source '{ds_def.name}': {e}"

                logger.error(msg)
                global_errors.append(msg)

                if self.mode == DegradationMode.STRICT:
                    return RunResult(
                        status=ExecutionStatus.FAILURE,
                        tasks=[],
                        global_errors=global_errors,
                        start_time=start_time,
                        end_time=time.time(),
                    )

        # 2. Run Tasks
        for task_config in cfg.analysis_tasks or []:
            if cancellation_token:
                cancellation_token.raise_if_cancelled()
            if timeout_ctx:
                timeout_ctx.check()

            # Check dependency
            if task_config.data_source_name not in data_sources_cache:
                msg = f"Skipping task '{task_config.name}': DataSource '{task_config.data_source_name}' not available."
                logger.warning(msg)
                tasks_results.append(
                    TaskResult(
                        task_name=task_config.name,
                        status=ExecutionStatus.SKIPPED,
                        error=msg,
                    )
                )
                if overall_status == ExecutionStatus.SUCCESS:
                    overall_status = ExecutionStatus.PARTIAL
                continue

            task_result = self._run_single_task(
                task_config,
                data_sources_cache,
                cancellation_token,
                timeout_ctx,
                executor,
            )
            tasks_results.append(task_result)

            if not task_result.is_success:
                if self.mode == DegradationMode.STRICT:
                    return RunResult(
                        status=ExecutionStatus.FAILURE,
                        tasks=tasks_results,
                        global_errors=global_errors,
                        start_time=start_time,
                        end_time=time.time(),
                    )
                else:
                    if overall_status == ExecutionStatus.SUCCESS:
                        overall_status = ExecutionStatus.PARTIAL

        # If we have global errors but processed some tasks, it's partial or failure?
        if global_errors and overall_status == ExecutionStatus.SUCCESS:
            overall_status = ExecutionStatus.PARTIAL

        return RunResult(
            status=overall_status,
            tasks=tasks_results,
            global_errors=global_errors,
            start_time=start_time,
            end_time=time.time(),
        )

    def _run_single_task(
        self,
        task_config: AnalysisTask,
        data_sources_cache: dict[str, pl.LazyFrame],
        cancellation_token: CancellationToken | None,
        timeout_ctx: TimeoutContext | None,
        executor: Executor | None,
    ) -> TaskResult:
        dataset = data_sources_cache[task_config.data_source_name]
        start = time.time()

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
            )

            status = ExecutionStatus.SUCCESS
            error_msg = None

            if exit_code != ExitCode.SUCCESS:
                status = ExecutionStatus.FAILURE
                # Try to extract error from raw results?
                # Or just generic error
                error_msg = f"Task failed with exit code {exit_code}"

            # Also check metrics for errors
            for r in raw_results:
                val = str(r.get("value", ""))
                if val.startswith("ERROR:"):
                    status = ExecutionStatus.FAILURE  # Partial failure of task?
                    # TaskResult currently binary success/failure.
                    # Maybe TaskStatus.PARTIAL if some metrics passed?

            return TaskResult(
                task_name=task_config.name,
                status=status,
                records=raw_results,
                violations=violations,
                error=error_msg,
                duration_seconds=time.time() - start,
            )

        except Exception as e:
            logger.error(f"Error running task '{task_config.name}': {e}", exc_info=True)
            return TaskResult(
                task_name=task_config.name,
                status=ExecutionStatus.FAILURE,
                error=str(e),
                duration_seconds=time.time() - start,
            )
