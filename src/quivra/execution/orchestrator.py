# src/quivra/execution/orchestrator.py

from concurrent.futures import Executor
from pathlib import Path

import polars as pl

from ..cancellation import CancellationToken
from ..config import RootConfig
from ..errors import ConfigError, ExecutionError, ExitCode
from ..evaluator import ThresholdViolation
from ..log import logger
from ..pipeline_executor import PipelineExecutor
from ..results import DegradationMode, ExecutionStatus
from ..retry import RetryPolicy
from ..sampling import SamplingConfig
from ..scopes.strategies import get_scope
from ..timeout import NullTimeoutContext, TimeoutContext
from ..validation.capabilities import validate_metric_capabilities


class PipelineOrchestrator:
    """
    Orchestrates the end-to-end data pipeline execution:
    1. Validation of capabilities
    2. Setup of execution environment
    3. Delegation to PipelineExecutor
    4. Result aggregation and error handling
    """

    def __init__(
        self,
        config: RootConfig,
        validate_only: bool = False,
        stream_output_path: Path | None = None,
        degradation_mode: str = "allow_partial",
        explain: bool = False,
        streaming: bool = False,
    ):
        self.cfg = config
        self.validate_only = validate_only
        self.stream_output_path = stream_output_path
        self.degradation_mode = degradation_mode
        self.explain = explain
        self.streaming = streaming

    def run(
        self,
        executor: Executor | None = None,
        timeout_ctx: TimeoutContext | NullTimeoutContext | None = None,
        cancellation_token: CancellationToken | None = None,
        retry_policy: RetryPolicy | None = None,
        sampling_config: SamplingConfig | None = None,
    ) -> tuple[pl.DataFrame, ExitCode, list[ThresholdViolation]]:
        """
        Executes the pipeline.

        Returns:
            (results_dataframe, exit_code, violations)
        """
        logger.info("Initializing pipeline executor...")

        # 1. Capability Validation
        validation_failures = self._validate_capabilities()

        # If validate only, we can stop here or proceed to dry run (future)
        if self.validate_only:
            # For now, just logging validation results if we don't do full execution
            pass

        # 2. Execution Setup
        # Filter out invalid tasks for execution to prevent hard crashes
        original_tasks = self.cfg.analysis_tasks

        # Only keep tasks that passed capability validation
        # But wait, we might want to report these failures as result rows later
        valid_tasks = [t for t in original_tasks if t.name not in validation_failures]
        self.cfg.analysis_tasks = valid_tasks

        mode = DegradationMode(self.degradation_mode)
        pipeline_exec = PipelineExecutor(
            mode=mode, explain=self.explain, streaming=self.streaming
        )

        # 3. Execution
        result = pipeline_exec.execute(
            self.cfg,
            cancellation_token=cancellation_token,
            timeout_ctx=timeout_ctx,
            executor=executor,
            retry_policy=retry_policy,
            sampling_config=sampling_config,
        )

        # 4. Result Processing
        exit_code, all_records, all_violations = self._process_results(
            result, validation_failures
        )

        # Restore original config
        self.cfg.analysis_tasks = original_tasks

        # Convert to DataFrame
        from ..output import results_to_dataframe

        df = results_to_dataframe(all_records)

        if self.stream_output_path:
            self._write_stream_output(df)
            # Return empty df to save memory
            return pl.DataFrame(), exit_code, all_violations

        return df, exit_code, all_violations

    def _validate_capabilities(self) -> dict[str, str]:
        """
        Validates metric capabilities against scope capabilities.
        Returns a dict of {task_name: error_message} for failed tasks.
        """
        validation_failures = {}
        for task_config in self.cfg.analysis_tasks:
            try:
                scope_cls = get_scope(task_config.scope)
                if scope_cls:
                    validate_metric_capabilities(
                        task_config, scope_cls.provides_capabilities
                    )
            except ConfigError as e:
                # If we are in validate_only mode and want to fail fast?
                # CLI logic said: "if validate_only: raise"
                if self.validate_only:
                    # Depending on strictness, we might want to just collect all errors or fail immediately
                    # Original code behavior was raising if validate_only
                    raise

                validation_failures[task_config.name] = str(e)
                logger.error(f"Task '{task_config.name}' configuration error: {e}")
            except Exception as e:
                logger.warning(
                    f"Could not validate capabilities for task {task_config.name}: {e}"
                )
        return validation_failures

    def _process_results(
        self, result, validation_failures: dict[str, str]
    ) -> tuple[ExitCode, list[dict], list[ThresholdViolation]]:
        exit_code = ExitCode.SUCCESS

        if result.status == ExecutionStatus.FAILURE:
            exit_code = ExitCode.METRIC_ERROR
        elif result.status == ExecutionStatus.PARTIAL:
            exit_code = ExitCode.PARTIAL_SUCCESS

        all_records = []
        all_violations = []

        # Process pipeline results
        for task in result.tasks:
            logger.info(
                f"Processing task {task.task_name} with {len(task.records)} records"
            )
            for record in task.records:
                record["task_name"] = task.task_name
            all_records.extend(task.records)
            all_violations.extend(task.violations)

            if task.error:
                all_records.append(
                    {
                        "task_name": task.task_name,
                        "metric": "DATASOURCE_ERROR",
                        "value": task.error,
                        "column": None,
                        "scope": None,
                    }
                )

        # Inject validation failures
        for t_name, err_msg in validation_failures.items():
            all_records.append(
                {
                    "task_name": t_name,
                    "metric": "TASK_CONFIG_ERROR",
                    "value": err_msg,
                    "column": None,
                    "scope": None,
                }
            )
            if exit_code == ExitCode.SUCCESS:
                exit_code = ExitCode.CONFIG_ERROR

        if result.global_errors:
            exit_code = ExitCode.DATA_ERROR

        # Check for threshold violations logic
        if all_violations and exit_code in (ExitCode.SUCCESS, ExitCode.PARTIAL_SUCCESS):
            has_actual_errors = any(
                str(r.get("value", "")).startswith("ERROR:") for r in all_records
            )
            if not has_actual_errors or exit_code == ExitCode.SUCCESS:
                exit_code = ExitCode.THRESHOLD_VIOLATION

        return exit_code, all_records, all_violations

    def _write_stream_output(self, df: pl.DataFrame):
        self.stream_output_path.parent.mkdir(parents=True, exist_ok=True)
        # Use sink_parquet to stream results to disk
        df.lazy().sink_parquet(self.stream_output_path)


def run_pipeline(
    cfg: RootConfig,
    validate_only: bool = False,
    stream_output_path: Path | None = None,
    degradation_mode: str = "allow_partial",
    executor: Executor | None = None,
    timeout_ctx: TimeoutContext | NullTimeoutContext | None = None,
    cancellation_token: CancellationToken | None = None,
    retry_policy: RetryPolicy | None = None,
    sampling_config: SamplingConfig | None = None,
    explain: bool = False,
    streaming: bool = False,
) -> tuple[pl.DataFrame, ExitCode, list[ThresholdViolation]]:
    """
    Convenience wrapper around PipelineOrchestrator.run().
    Compatible with existing calls in main using functional style.
    """
    orchestrator = PipelineOrchestrator(
        config=cfg,
        validate_only=validate_only,
        stream_output_path=stream_output_path,
        degradation_mode=degradation_mode,
        explain=explain,
        streaming=streaming,
    )
    return orchestrator.run(
        executor=executor,
        timeout_ctx=timeout_ctx,
        cancellation_token=cancellation_token,
        retry_policy=retry_policy,
        sampling_config=sampling_config,
    )
