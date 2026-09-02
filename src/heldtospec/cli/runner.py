import time
from collections.abc import Iterable
from concurrent.futures import Executor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl

from ..actions import (
    ResultAction,
    configured_output_actions,
    execute_result_actions,
)
from ..api import ValidationResult
from ..cancellation import CancellationToken
from ..config import RootConfig
from ..errors import ExitCode
from ..evaluator import is_error_record
from ..health import HealthStatus
from ..history import HistoricalMetricResult, HistoricalRun, ResultStore
from ..log import logger
from ..pipeline_executor import PipelineExecutor
from ..planning import ExecutionPlan, build_execution_plan
from ..progress import ProgressCallback
from ..results import DegradationMode, ExecutionStatus, RunResult, TaskResult
from ..retry import RetryPolicy
from ..sampling import SamplingConfig
from ..timeout import NullTimeoutContext, TimeoutContext
from ..validation.thresholds import ThresholdViolation
from .output import results_to_dataframe

#: How a run's exit code is recorded in the history database.
#:
#: This was an inline `if/elif` testing three of the ten `ExitCode` values and
#: defaulting everything else to `"success"`, so six failure modes were stored
#: as successful runs. Verified end-to-end: a config whose data source did not
#: exist exited 2 (`DATA_ERROR`) and wrote `status='success'`.
#:
#: Kept at module scope so a test can assert it covers every `ExitCode`; the
#: lookup falls back to `"unknown"` rather than `"success"`, so a code added
#: without updating this map is visible rather than flattering.
RUN_STATUS_BY_EXIT_CODE = {
    ExitCode.SUCCESS: "success",
    ExitCode.CONFIG_ERROR: "failure",
    ExitCode.DATA_ERROR: "failure",
    ExitCode.METRIC_ERROR: "failure",
    ExitCode.UNEXPECTED_ERROR: "failure",
    ExitCode.PLUGIN_ERROR: "failure",
    ExitCode.TIMEOUT_ERROR: "failure",
    ExitCode.CANCELLED: "failure",
    ExitCode.PARTIAL_SUCCESS: "partial",
    ExitCode.THRESHOLD_VIOLATION: "partial",
}


def _resolve_result_actions(
    cfg: RootConfig,
    result_actions: Iterable[ResultAction],
    *,
    execute_configured_outputs: bool,
    validate_only: bool,
) -> tuple[ResultAction, ...]:
    declared = tuple(result_actions)
    if not all(isinstance(action, ResultAction) for action in declared):
        raise TypeError("result_actions must contain only ResultAction instances")
    configured = configured_output_actions(cfg.outputs)
    if execute_configured_outputs and not validate_only:
        return declared + configured
    return declared


def _empty_config_result(
    cfg: RootConfig, actions: tuple[ResultAction, ...]
) -> ValidationResult:
    """Return an explicit configuration failure for a run with no checks."""
    message = "Configuration defines no validation tasks"
    frame = results_to_dataframe(
        [
            {
                "task_name": "__pipeline__",
                "dataset": None,
                "scope": None,
                "column": None,
                "metric": "TASK_CONFIG_ERROR",
                "value": message,
                "error": message,
                "duration_ms": 0.0,
            }
        ]
    )
    result = ValidationResult.from_pipeline(
        frame,
        ExitCode.CONFIG_ERROR,
        config=cfg,
        metadata={"config_only": False},
        task_outcomes=[
            {
                "name": "__pipeline__",
                "status": "config_error",
                "record_count": 1,
                "violation_count": 0,
                "duration_seconds": 0.0,
                "error": message,
            }
        ],
    )
    execute_result_actions(result, actions)
    return result


def _validated_config_result(
    config: RootConfig,
    original_tasks: list[Any],
    plan: ExecutionPlan,
) -> ValidationResult:
    """Build the canonical result for a data-free configuration validation."""
    logger.info("Config validated successfully (no metrics executed).")
    task_names = [
        *(task.name for task in original_tasks),
        *(task.name for task in config.document),
    ]
    return ValidationResult.from_pipeline(
        results_to_dataframe([]),
        ExitCode.SUCCESS,
        config=config,
        metadata={"config_only": True, "plan_id": plan.plan_id},
        task_outcomes=[
            {
                "name": name,
                "status": "validated",
                "record_count": 0,
                "violation_count": 0,
                "duration_seconds": 0.0,
                "error": None,
            }
            for name in task_names
        ],
    )


def _execute_plan(
    plan: ExecutionPlan,
    config: RootConfig,
    *,
    degradation_mode: str,
    explain: bool,
    explain_optimized: bool,
    streaming: bool,
    profile_timing: bool,
    batch_metrics: bool,
    cancellation_token: CancellationToken | None,
    timeout_ctx: TimeoutContext | NullTimeoutContext | None,
    executor: Executor | None,
    retry_policy: RetryPolicy | None,
    sampling_config: SamplingConfig | None,
    on_progress: ProgressCallback | None,
    health: HealthStatus,
    started_at: float,
) -> tuple[PipelineExecutor, RunResult]:
    """Execute a verified plan and keep health state accurate on interruption."""
    logger.info("Initializing pipeline executor from plan %s...", plan.plan_id)
    pipeline_executor = PipelineExecutor(
        mode=DegradationMode(degradation_mode),
        explain=explain,
        explain_optimized=explain_optimized,
        streaming=streaming,
        profile_timing=profile_timing,
        batch_metrics=batch_metrics,
        defer_terminal_hooks=True,
        planned_hooks=plan.hook_implementations(),
    )
    plan.verify_implementations()
    try:
        result = pipeline_executor.execute(
            config,
            cancellation_token=cancellation_token,
            timeout_ctx=timeout_ctx,
            executor=executor,
            retry_policy=retry_policy,
            sampling_config=sampling_config,
            on_progress=on_progress,
            planned_sources=plan.source_frames(),
            planned_source_errors=plan.source_errors(),
        )
    except BaseException:
        health.record_run_complete(
            duration_ms=(time.perf_counter() - started_at) * 1000,
            success=False,
        )
        raise
    return pipeline_executor, result


def _flatten_run_result(
    result: RunResult,
    task_sources: dict[str, str],
) -> tuple[list[dict[str, Any]], list[ThresholdViolation], ExitCode]:
    """Flatten task-domain results and derive their initial process status."""
    exit_code = ExitCode.SUCCESS
    if result.status == ExecutionStatus.FAILURE:
        exit_code = ExitCode.METRIC_ERROR
    elif result.status == ExecutionStatus.PARTIAL:
        exit_code = ExitCode.PARTIAL_SUCCESS

    records: list[dict[str, Any]] = []
    violations: list[ThresholdViolation] = []
    for task in result.tasks:
        logger.info(
            "Processing task %s with %d records", task.task_name, len(task.records)
        )
        for record in task.records:
            record["task_name"] = task.task_name
            record["dataset"] = task_sources.get(task.task_name, record.get("dataset"))
        records.extend(task.records)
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
                    "column": None,
                    "scope": None,
                }
            )

    if result.global_errors and exit_code != ExitCode.PARTIAL_SUCCESS:
        exit_code = ExitCode.DATA_ERROR
    if violations and exit_code in (ExitCode.SUCCESS, ExitCode.PARTIAL_SUCCESS):
        has_actual_errors = any(is_error_record(record) for record in records)
        if not has_actual_errors or exit_code == ExitCode.SUCCESS:
            exit_code = ExitCode.THRESHOLD_VIOLATION
    return records, violations, exit_code


def _ensure_checks_executed(
    records: list[dict[str, Any]], exit_code: ExitCode
) -> tuple[pl.DataFrame, ExitCode]:
    """Turn an otherwise-green empty execution into an explicit failure."""
    frame = results_to_dataframe(records)
    if not frame.is_empty() or exit_code != ExitCode.SUCCESS:
        return frame, exit_code
    message = "Pipeline completed without executing any metric checks"
    records.append(
        {
            "task_name": "__pipeline__",
            "dataset": None,
            "scope": None,
            "column": None,
            "metric": "NO_CHECKS_EXECUTED",
            "value": message,
            "error": message,
            "duration_ms": 0.0,
        }
    )
    return results_to_dataframe(records), ExitCode.CONFIG_ERROR


def _baseline_observation(
    record: dict[str, Any], store: ResultStore, baseline_runs: int
) -> tuple[str, str | None, float] | None:
    """Return a baseline log message and absolute percentage change."""
    if is_error_record(record):
        return None
    task_name = str(record.get("task_name", "unknown"))
    metric_name = str(record.get("metric", "unknown"))
    column = record.get("column")
    baseline = store.get_baseline_metric(
        source_name=task_name,
        metric_name=metric_name,
        column_name=column,
        limit=baseline_runs,
    )
    if not baseline:
        return None

    try:
        value = record.get("value")
        if value is None:
            raise TypeError("metric value is missing")
        if hasattr(value, "item"):
            value = value.item()
        numeric_value = float(value)
    except (ValueError, TypeError):
        return None

    average = sum(baseline) / len(baseline)
    if average == 0:
        percentage = 0.0 if numeric_value == 0 else float("inf")
    else:
        percentage = ((numeric_value - average) / average) * 100
    label = f"Metric {metric_name} ({task_name}"
    if column:
        label += f", col={column}"
    label += (
        f"): Current={numeric_value:.4f}, Baseline={average:.4f} "
        f"(Delta: {percentage:+.2f}%)"
    )
    return label, column, abs(percentage)


def _apply_baseline_comparison(
    frame: pl.DataFrame,
    records: list[dict[str, Any]],
    violations: list[ThresholdViolation],
    exit_code: ExitCode,
    *,
    enabled: bool,
    db_path: str,
    baseline_runs: int,
    tolerance: float | None,
) -> tuple[pl.DataFrame, ExitCode, ResultStore | None]:
    """Compare before saving so a run never becomes part of its own baseline."""
    if not enabled:
        return frame, exit_code, None
    try:
        store = ResultStore(db_path)
        logger.info("Comparing results against %d-run baseline...", baseline_runs)
        for record in records:
            observation = _baseline_observation(record, store, baseline_runs)
            if observation is None:
                continue
            message, column, absolute_change = observation
            if tolerance is None or absolute_change <= tolerance:
                logger.info(message)
                continue
            logger.warning("%s - exceeds tolerance", message)
            violations.append(
                ThresholdViolation(
                    metric=f"{record.get('metric', 'unknown')}:baseline_deviation_pct",
                    column=column,
                    value=round(absolute_change, 4),
                    threshold_type="max",
                    threshold=tolerance,
                )
            )
            if exit_code in (ExitCode.SUCCESS, ExitCode.PARTIAL_SUCCESS):
                exit_code = ExitCode.THRESHOLD_VIOLATION
        return frame, exit_code, store
    except Exception as error:
        logger.error("History operation failed: %s", error)
        records.append(
            {
                "task_name": "__pipeline__",
                "dataset": None,
                "scope": None,
                "column": None,
                "metric": "HISTORY_BASELINE_ERROR",
                "value": str(error),
                "error": str(error),
                "duration_ms": 0.0,
            }
        )
        return results_to_dataframe(records), ExitCode.DATA_ERROR, None


def _terminal_actions(
    result: ValidationResult,
    *,
    history_store: ResultStore | None,
    store_results: bool,
    db_path: str,
    stream_output_path: Path | None,
    post_run_actions: tuple[ResultAction, ...],
) -> list[ResultAction]:
    """Build ordered persistence, streaming, and output actions."""
    actions: list[ResultAction] = []
    if store_results:
        history_metric_count = sum(
            1 for record in result.records if record["status"] != "error"
        )

        def persist_history(canonical_result: ValidationResult) -> None:
            store = history_store if history_store is not None else ResultStore(db_path)
            count = _persist_history(canonical_result, store)
            logger.info("Persisted %d metric results to %s", count, db_path)

        actions.append(
            ResultAction(
                name="history",
                callback=persist_history,
                details={"path": db_path, "metric_count": history_metric_count},
            )
        )

    if stream_output_path:

        def write_stream(canonical_result: ValidationResult) -> None:
            stream_output_path.parent.mkdir(parents=True, exist_ok=True)
            canonical_result.results.lazy().sink_parquet(stream_output_path)
            canonical_result.metadata["stream_output_path"] = str(stream_output_path)

        actions.append(
            ResultAction(
                name="stream_output",
                callback=write_stream,
                required=True,
                failure_exit_code=ExitCode.DATA_ERROR,
                details={"path": str(stream_output_path)},
            )
        )
    actions.extend(post_run_actions)
    return actions


def _complete_run(
    result: ValidationResult,
    actions: list[ResultAction],
    health: HealthStatus,
    pipeline_executor: PipelineExecutor,
    started_at: float,
) -> None:
    """Run terminal effects and hooks while preserving the first interruption."""
    pending_error: BaseException | None = None
    try:
        execute_result_actions(result, actions)
    except BaseException as error:
        pending_error = error

    health.record_run_complete(
        duration_ms=(time.perf_counter() - started_at) * 1000,
        success=result.passed,
    )
    try:
        pipeline_executor.hook_manager.on_pipeline_end(result)
    except BaseException as error:
        if pending_error is None:
            pending_error = error
        else:
            logger.error(
                "Terminal hook interrupted while another error was active: %s", error
            )
    if pending_error is not None:
        raise pending_error


def run_pipeline(
    cfg: RootConfig,
    validate_only: bool = False,
    stream_output_path: Path | None = None,
    # New options
    # None = derive from cfg.degradation.continue_on_error (fails closed).
    # An explicit "strict"/"allow_partial" overrides the config.
    degradation_mode: str | None = None,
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
    # History options
    store_results: bool = False,
    db_path: str = ".heldtospec/history.db",
    compare_to_baseline: bool = False,
    baseline_runs: int = 5,
    baseline_tolerance: float | None = None,
    on_progress: ProgressCallback | None = None,
    result_actions: Iterable[ResultAction] = (),
    execute_configured_outputs: bool = False,
) -> ValidationResult:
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
        store_results: If True, save execution results to local history database.
        db_path: Path to the SQLite history database.
        compare_to_baseline: If True, check results against historical average.
        baseline_runs: Number of past runs to use for baseline calculation.
        baseline_tolerance: Percentage deviation from the baseline that fails
            the run. None (the default) reports without enforcing.
        on_progress: Optional callback receiving completed and total slice counts.
        result_actions: Ordered post-validation actions over the canonical result.
        execute_configured_outputs: Execute the config's ``outputs`` list. It is
            always resolved and validated, but library calls leave execution off.

    Returns:
        The canonical ValidationResult. It remains iterable as the historical
        ``(results_dataframe, exit_code, violations)`` tuple.
    """

    post_run_actions = _resolve_result_actions(
        cfg,
        result_actions,
        execute_configured_outputs=execute_configured_outputs,
        validate_only=validate_only,
    )

    if degradation_mode is None:
        continue_on_error = getattr(cfg.degradation, "continue_on_error", False)
        degradation_mode = "allow_partial" if continue_on_error else "strict"

    if not validate_only and not (cfg.analysis_tasks or cfg.document):
        return _empty_config_result(cfg, post_run_actions)

    run_started_at = time.perf_counter()
    plan = build_execution_plan(
        cfg,
        output_actions=post_run_actions,
        degradation_mode=degradation_mode,
        executor=executor,
        retry_policy=retry_policy,
        sampling_config=sampling_config,
        streaming=streaming,
        batch_metrics=batch_metrics,
        inspect_sources=not validate_only,
        cancellation_token=cancellation_token,
        timeout_ctx=timeout_ctx,
    )
    execution_cfg = plan.materialize_config()
    original_tasks = list(execution_cfg.analysis_tasks)

    if validate_only:
        return _validated_config_result(execution_cfg, original_tasks, plan)

    # Health begins only after a valid plan exists. Invalid configuration and
    # unresolved plugins are preflight failures, not partially started runs.
    health = HealthStatus()
    health.record_run_start()

    pipeline_exec, result = _execute_plan(
        plan,
        execution_cfg,
        degradation_mode=degradation_mode,
        explain=explain,
        explain_optimized=explain_optimized,
        streaming=streaming,
        profile_timing=profile_timing,
        batch_metrics=batch_metrics,
        cancellation_token=cancellation_token,
        timeout_ctx=timeout_ctx,
        executor=executor,
        retry_policy=retry_policy,
        sampling_config=sampling_config,
        on_progress=on_progress,
        health=health,
        started_at=run_started_at,
    )

    task_sources = {task.name: task.data_source_name for task in original_tasks}
    task_sources.update({task.name: task.source for task in execution_cfg.document})
    all_records, all_violations, exit_code = _flatten_run_result(result, task_sources)
    df, exit_code = _ensure_checks_executed(all_records, exit_code)

    df, exit_code, history_store = _apply_baseline_comparison(
        df,
        all_records,
        all_violations,
        exit_code,
        enabled=compare_to_baseline,
        db_path=db_path,
        baseline_runs=baseline_runs,
        tolerance=baseline_tolerance,
    )

    public_result = _build_public_result(
        df,
        exit_code,
        all_violations,
        execution_cfg,
        result.tasks,
        run_started_at,
    )
    public_result.metadata["plan_id"] = plan.plan_id
    _record_sampling(public_result, sampling_config, execution_cfg)
    actions = _terminal_actions(
        public_result,
        history_store=history_store,
        store_results=store_results,
        db_path=db_path,
        stream_output_path=stream_output_path,
        post_run_actions=post_run_actions,
    )
    _complete_run(public_result, actions, health, pipeline_exec, run_started_at)
    return public_result


def _describe_sampling(sampling: SamplingConfig) -> dict[str, object]:
    return {
        "strategy": str(getattr(sampling.strategy, "value", sampling.strategy)),
        "size": sampling.size,
        "seed": sampling.seed,
        "stratify_col": sampling.stratify_col,
    }


def _record_sampling(
    result: ValidationResult,
    run_sampling: SamplingConfig | None,
    config: RootConfig,
) -> None:
    """State in the result that only part of the data was examined.

    A sampled run and a full run were indistinguishable. On a file of 10,000
    clean rows followed by 5 bad ones, the full run exited 3 on a `column_max`
    threshold and `--sample --sample-size 100` exited 0 with `"passed": true` -
    and nothing in the JSON said the gate had seen 1% of the data. Sampling was
    an INFO log line, which finding 443 established is where nobody looks on a
    green build.

    `plan_id` and `config_identity` do differ between the two runs, so a history
    store cannot conflate them - but both are opaque hashes, and a consumer
    reading `passed` learns nothing from them.

    The key is absent when nothing was sampled, so its presence is the signal.
    """
    per_source: dict[str, dict[str, object]] = {}
    for source in getattr(config, "data_sources", None) or []:
        for entry in getattr(source, "files", None) or []:
            sampling = getattr(entry, "sampling", None)
            if sampling is not None and getattr(sampling, "enabled", True):
                alias = getattr(entry, "alias", None) or "?"
                per_source[f"{source.name}.{alias}"] = _describe_sampling(sampling)

    run = (
        _describe_sampling(run_sampling)
        if run_sampling is not None and run_sampling.enabled
        else None
    )
    if run is None and not per_source:
        return
    result.metadata["sampling"] = {"run": run, "sources": per_source}


def _build_public_result(
    frame: pl.DataFrame,
    exit_code: ExitCode,
    violations: list[ThresholdViolation],
    config: RootConfig,
    tasks: list[TaskResult],
    started_at: float,
) -> ValidationResult:
    """Convert execution-domain state once, after metric truth is complete."""
    from .. import __version__

    metadata = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": time.perf_counter() - started_at,
        "heldtospec_version": __version__,
        "metrics_count": frame.height,
        "violations_count": len(violations),
        "config_only": False,
    }
    task_outcomes = [
        {
            "name": task.task_name,
            "status": task.status.value,
            "record_count": len(task.records),
            "violation_count": len(task.violations),
            "duration_seconds": task.duration_seconds,
            "error": task.error,
        }
        for task in tasks
    ]
    return ValidationResult.from_pipeline(
        frame,
        exit_code,
        violations,
        config=config,
        metadata=metadata,
        task_outcomes=task_outcomes,
    )


def _persist_history(result: ValidationResult, store: ResultStore) -> int:
    """Persist the canonical result and return the number of metric rows."""
    timestamp = datetime.fromisoformat(str(result.metadata["timestamp"]))
    run_id = str(result.metadata["run_id"])
    run_model = HistoricalRun(
        run_id=run_id,
        timestamp=timestamp,
        config_hash=result.config_identity or "unknown",
        status=RUN_STATUS_BY_EXIT_CODE.get(ExitCode(result.exit_code), "unknown"),
        duration_ms=int(float(result.metadata.get("duration_seconds", 0.0)) * 1000),
        # Carry the sampling record into history. Without it a run that
        # examined 100 of 10,005 rows was stored beside full runs with nothing
        # to tell them apart, and `get_metric_history` - which filters on
        # source, metric and column, not on how the run was executed - returned
        # `[100.0, 10005.0, 10005.0, 10005.0]` as one baseline series. That does
        # not merely add an outlier: it inflates the deviation so far that a
        # genuine drop stops looking anomalous. One sampled run silently
        # disables anomaly detection for that metric.
        metadata={
            "project_name": "default",
            "environment": "local",
            **(
                {"sampling": result.metadata["sampling"]}
                if result.metadata.get("sampling")
                else {}
            ),
        },
    )

    metric_results: list[HistoricalMetricResult] = []
    for record in result.records:
        if record["status"] == "error":
            continue
        val = record.get("value")
        val_float: float | None = None
        val_str: str | None = None
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            val_float = float(val)
        elif val is not None:
            try:
                val_float = float(val)
            except (ValueError, TypeError):
                val_str = str(val)

        metric_results.append(
            HistoricalMetricResult(
                run_id=run_id,
                source_name=str(record.get("task", "unknown")),
                metric_name=str(record.get("metric", "unknown")),
                column_name=record.get("column"),
                metric_value=val_float,
                metric_value_str=val_str,
                attributes={
                    "scope": record.get("scope") or "global",
                    "slice": record.get("slice", {}),
                },
                passed=record["status"] not in {"failed", "error"},
            )
        )

    store.save_run(run_model, metric_results)
    return len(metric_results)
