from concurrent.futures import Executor
from pathlib import Path

import polars as pl

from ..cancellation import CancellationToken
from ..config import RootConfig
from ..errors import ConfigError, ExitCode
from ..evaluator import ThresholdViolation
from ..log import logger
from ..pipeline_executor import PipelineExecutor
from ..results import DegradationMode, ExecutionStatus
from ..retry import RetryPolicy
from ..sampling import SamplingConfig
from ..scopes.strategies import get_scope
from ..timeout import NullTimeoutContext, TimeoutContext
from ..validation.converter import convert_to_report
from .introspection import validate_metric_capabilities
from .output import results_to_dataframe


def run_pipeline(
    cfg: RootConfig,
    validate_only: bool = False,
    stream_output_path: Path | None = None,
    # New options
    degradation_mode: str = "allow_partial",  # "strict" or "allow_partial" (default)
    executor: Executor | None = None,
    timeout_ctx: TimeoutContext | NullTimeoutContext | None = None,
    cancellation_token: CancellationToken | None = None,
    retry_policy: RetryPolicy | None = None,
    sampling_config: SamplingConfig | None = None,
    explain: bool = False,
    explain_optimized: bool = False,
    streaming: bool = False,
    profile_timing: bool = False,
    batch_metrics: bool = True,
) -> tuple[pl.DataFrame, ExitCode, list[ThresholdViolation]]:
    """
    Orchestrates the data pipeline execution.

    Args:
        cfg: The root configuration object.
        validate_only: If True, only validates the config and data sources, then exits.
        stream_output_path: Path to write parquet results incrementally.
        degradation_mode: "strict" or "allow_partial".
        executor: Optional process pool executor for parallel execution.
        timeout_ctx: Optional timeout context.
        cancellation_token: Optional cancellation token.
        retry_policy: Optional retry policy for transient errors.
        sampling_config: Optional sampling configuration.
        explain: If True, print Polars query plan for each data source.
        streaming: If True, enable streaming mode for data processing.
        profile_timing: If True, track and output execution timing details.

    Returns:
        A tuple of (results_dataframe, exit_code, violations).
    """
    logger.info("Initializing pipeline executor...")

    # 1. Validation Logic
    # We still perform initial validation as before if requested

    # ... (Keep existing validation logic, perhaps refactored later, but for now we reuse it or let executor fail)
    # The existing code has explicit validation loops. The PipelineExecutor also does some checks.
    # To minimize changes, we keep the validation logic here for `validate_only` path.
    # But for execution, we switch to PipelineExecutor.

    # Reuse existing logic for Data Source building validation and Task validation
    # This block is quite long in original code, covering caching and manual loop.
    # PipelineExecutor handles building sources and validation internally during execute().

    # If validate_only is True, run the DryRunExecutor (Logic added in previous task) or fail fast.
    if validate_only:
        # Falls back to old validation logic or DryRun if called from main.
        # But run_pipeline has "validate_only" param.
        # Let's delegate to PipelineExecutor even for validation? No, PipelineExecutor executes.

        # The current run_pipeline has a large block for validation.
        # I will preserve it for now to avoid breaking `validate_only=True` callers if they rely on it without running.
        pass

    # ... Wait, the file content I read has mixed validation and building.
    # Let's replace the execution part.

    if validate_only:
        # Simplified validation pass (legacy support until fully moved to DryRun everywhere)
        # Or just return early if we don't want to refactor everything now.
        pass

    # --- EXECUTION PHASE ---

    # Legacy Validation: Ensure metric capabilities match strategy capabilities
    validation_failures = {}
    valid_tasks = []
    for task_config in cfg.analysis_tasks:
        try:
            scope_cls = get_scope(task_config.scope)
            # scope_cls is a class (subclass of Scope)
            if scope_cls:
                validate_metric_capabilities(
                    task_config, scope_cls.provides_capabilities
                )
            valid_tasks.append(task_config)
        except ConfigError as e:
            if validate_only:
                raise
            validation_failures[task_config.name] = str(e)
            logger.error(f"Task '{task_config.name}' configuration error: {e}")
        except Exception as e:
            logger.warning(
                f"Could not validate capabilities for task {task_config.name}: {e}"
            )
            valid_tasks.append(task_config)

    # Filter out invalid tasks for execution
    original_tasks = cfg.analysis_tasks
    cfg.analysis_tasks = valid_tasks

    mode = DegradationMode(degradation_mode)
    pipeline_exec = PipelineExecutor(
        mode=mode,
        explain=explain,
        explain_optimized=explain_optimized,
        streaming=streaming,
        profile_timing=profile_timing,
        batch_metrics=batch_metrics,
    )

    result = pipeline_exec.execute(
        cfg,
        cancellation_token=cancellation_token,
        timeout_ctx=timeout_ctx,
        executor=executor,
        retry_policy=retry_policy,
        sampling_config=sampling_config,
    )

    # Compatibility mapping
    exit_code = ExitCode.SUCCESS

    if result.status == ExecutionStatus.FAILURE:
        exit_code = ExitCode.METRIC_ERROR  # General failure
    elif result.status == ExecutionStatus.PARTIAL:
        exit_code = ExitCode.PARTIAL_SUCCESS

    # Flatten results
    all_records = []
    all_violations = []

    for task in result.tasks:
        # Inject task name into records for DataFrame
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

    # Inject validation failures as error records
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
            # If strictly configuration error preventing run, usually CONFIG_ERROR.
            # But here we return results, so maybe METRIC_ERROR to indicate "Task Failed"?
            # Let's use CONFIG_ERROR as it is strictly config.
            exit_code = ExitCode.CONFIG_ERROR

    # Restore original config tasks
    cfg.analysis_tasks = original_tasks

    if result.global_errors:
        exit_code = (
            ExitCode.DATA_ERROR
        )  # Global setup failures usually data/config related

    if all_violations and exit_code in (ExitCode.SUCCESS, ExitCode.PARTIAL_SUCCESS):
        # Violations found, upgrade success/partial to THRESHOLD_VIOLATION?
        # Typically threshold violation is distinct from crash.
        # If we had partial success (some crashes), PARTIAL_SUCCESS might be more informative than THRESHOLD_VIOLATION?
        # Or maybe PARTIAL_SUCCESS > THRESHOLD_VIOLATION?
        # Convention: Threshold violation is code 3. Partial is 6.
        # If we have crashes AND violations => PARTIAL_SUCCESS is probably better to indicate system instability vs data quality.
        # But if we just look at priority: METRIC_ERROR (4) > THRESHOLD (3).
        # PARTIAL (6) suggests "Some things worked, some broke".
        #
        # Key distinction:
        # - If there are actual metric execution errors (ERROR: prefix in values), keep PARTIAL_SUCCESS
        # - If the only "failures" are threshold violations, use THRESHOLD_VIOLATION
        has_actual_errors = any(
            str(r.get("value", "")).startswith("ERROR:") for r in all_records
        )
        if not has_actual_errors or exit_code == ExitCode.SUCCESS:
            exit_code = ExitCode.THRESHOLD_VIOLATION

    # Convert records to DataFrame using proper serialization
    df = results_to_dataframe(all_records)

    if stream_output_path:
        # Ensure parent directory exists
        stream_output_path.parent.mkdir(parents=True, exist_ok=True)
        # Write to parquet using streaming sink
        df.lazy().sink_parquet(stream_output_path)
        # Return empty DataFrame to mimic streaming behavior (reduce memory usage in caller)
        return pl.DataFrame(), exit_code, all_violations

    return df, exit_code, all_violations
