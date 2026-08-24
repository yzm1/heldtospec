import time
from concurrent.futures import Executor
from pathlib import Path

import polars as pl

from ..cancellation import CancellationToken
from ..config import RootConfig
from ..errors import ConfigError, ExitCode
from ..evaluator import is_error_record
from ..health import HealthStatus
from ..history import HistoricalMetricResult, HistoricalRun, ResultStore
from ..log import logger
from ..pipeline_executor import PipelineExecutor
from ..progress import ProgressCallback
from ..results import DegradationMode, ExecutionStatus
from ..retry import RetryPolicy
from ..sampling import SamplingConfig
from ..scopes.strategies import get_scope
from ..timeout import NullTimeoutContext, TimeoutContext
from ..validation.thresholds import ThresholdViolation
from .introspection import validate_metric_capabilities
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
    db_path: str = ".quivra/history.db",
    compare_to_baseline: bool = False,
    baseline_runs: int = 5,
    baseline_tolerance: float | None = None,
    on_progress: ProgressCallback | None = None,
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
        store_results: If True, save execution results to local history database.
        db_path: Path to the SQLite history database.
        compare_to_baseline: If True, check results against historical average.
        baseline_runs: Number of past runs to use for baseline calculation.
        baseline_tolerance: Percentage deviation from the baseline that fails
            the run. None (the default) reports without enforcing.
        on_progress: Optional callback receiving completed and total slice counts.

    Returns:
        A tuple of (results_dataframe, exit_code, violations).
    """

    # The health endpoints existed and reported fiction: nothing anywhere
    # called set_state / record_run_start / record_run_complete, so after a
    # successful run `/ready` still answered 503 "Starting" and `/metrics`
    # still reported run_count 0. A readiness probe pointed at quivra would
    # never have passed. This is the one production entry point every run goes
    # through, so it is where the status belongs.
    health = HealthStatus()
    health.record_run_start()
    run_started_at = time.perf_counter()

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
    original_tasks = list(cfg.analysis_tasks)
    valid_tasks = []
    for task_config in original_tasks:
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

    # Build an isolated execution config instead of temporarily rewriting the
    # caller's RootConfig. The old mutate/restore sequence leaked the filtered
    # task list to hooks during execution and left the caller modified if the
    # executor raised before the restore line.
    execution_cfg = cfg.model_copy(
        update={"analysis_tasks": valid_tasks},
        deep=True,
    )

    # `validate_only` means "check the config, don't compute metrics". Both
    # branches that claimed to handle it above were bare `pass`, so the flag was
    # documented but inert: callers (including quivra.validate_config) executed
    # the entire pipeline and then judged the *config* by the *data's* exit code.
    if validate_only:
        if validation_failures:
            detail = "; ".join(f"{k}: {v}" for k, v in validation_failures.items())
            raise ConfigError(f"Task configuration errors: {detail}")
        logger.info("Config validated successfully (no metrics executed).")
        return results_to_dataframe([]), ExitCode.SUCCESS, []

    # Resolve the degradation policy. An explicit argument wins; otherwise the
    # config's own policy decides. Previously this read only the argument, so
    # `degradation.continue_on_error` in YAML had no effect whatsoever and a
    # completely missing data file still produced exit code 0.
    if degradation_mode is None:
        continue_on_error = getattr(cfg.degradation, "continue_on_error", False)
        degradation_mode = "allow_partial" if continue_on_error else "strict"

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
        execution_cfg,
        cancellation_token=cancellation_token,
        timeout_ctx=timeout_ctx,
        executor=executor,
        retry_policy=retry_policy,
        sampling_config=sampling_config,
        on_progress=on_progress,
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
    task_sources = {task.name: task.data_source_name for task in original_tasks}

    for task in result.tasks:
        # Inject stable run identity into every record. ``watch learn`` and
        # ``watch run`` key baselines by dataset/task/metric/column, but the
        # pipeline previously emitted only the latter three. As a result,
        # Quivra's own ``--format json`` files could not be consumed by its
        # documented anomaly workflow.
        logger.info(
            f"Processing task {task.task_name} with {len(task.records)} records"
        )
        for record in task.records:
            record["task_name"] = task.task_name
            record["dataset"] = task_sources.get(task.task_name)
        all_records.extend(task.records)
        all_violations.extend(task.violations)

        if task.error:
            all_records.append(
                {
                    "task_name": task.task_name,
                    "dataset": task_sources.get(task.task_name),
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
                "dataset": task_sources.get(t_name),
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

    if result.global_errors and exit_code != ExitCode.PARTIAL_SUCCESS:
        # A data-source failure with surviving successful work is precisely the
        # degradation contract represented by PARTIAL_SUCCESS. Preserve that
        # semantic result instead of collapsing it to total DATA_ERROR.
        exit_code = ExitCode.DATA_ERROR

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
        has_actual_errors = any(is_error_record(r) for r in all_records)
        if not has_actual_errors or exit_code == ExitCode.SUCCESS:
            exit_code = ExitCode.THRESHOLD_VIOLATION

    # Convert records to DataFrame using proper serialization
    df = results_to_dataframe(all_records)

    # --- HISTORY & PERSISTENCE ---
    if store_results or compare_to_baseline:
        try:
            store = ResultStore(db_path)

            # The comparison runs BEFORE the save. It used to run after, so
            # `get_baseline_metric` returned the current run as part of its own
            # baseline and the reported deviation was diluted by exactly one
            # sample. For a metric that doubled:
            #
            #   --baseline-runs 1: baseline=[200.0]              reported  +0.00%
            #   --baseline-runs 2: baseline=[200.0, 100.0]       reported +33.33%
            #   --baseline-runs 5: baseline=[200.0, 100.0, ...]  reported +60.00%
            #
            # against a true +100.00% in every case - and at a one-run window the
            # check compared the value against itself and reported no change.
            if compare_to_baseline:
                logger.info(
                    f"Comparing results against {baseline_runs}-run baseline..."
                )
                # Iterate over records and check against store
                for record in all_records:
                    if is_error_record(record):
                        continue

                    t_name = record.get("task_name", "unknown")
                    m_name = record.get("metric", "unknown")
                    col = record.get("column")

                    # Retrieve baseline values
                    baseline_values = store.get_baseline_metric(
                        source_name=t_name,
                        metric_name=m_name,
                        column_name=col,
                        limit=baseline_runs,
                    )

                    if baseline_values:
                        avg_baseline = sum(baseline_values) / len(baseline_values)
                        val = record.get("value")
                        try:
                            # If value is numeric string or number
                            if val is None:
                                raise TypeError("metric value is missing")
                            if hasattr(val, "item"):
                                val = val.item()
                            val_f = float(val)

                            delta = val_f - avg_baseline
                            if avg_baseline == 0:
                                # A zero-to-nonzero transition is the largest
                                # possible relative change, not no change. The
                                # old fallback reported 0%, so even a zero
                                # tolerance could not catch it.
                                pct_change = 0.0 if val_f == 0 else float("inf")
                            else:
                                pct_change = (delta / avg_baseline) * 100

                            log_msg = f"Metric {m_name} ({t_name}"
                            if col:
                                log_msg += f", col={col}"
                            log_msg += f"): Current={val_f:.4f}, Baseline={avg_baseline:.4f} (Delta: {pct_change:+.2f}%)"

                            # "just log for now" is what the removed comment
                            # said, and the flag's help text said "Enforce
                            # checks against historical baseline". Nothing was
                            # enforced: no exit code, no violation, so a
                            # drifted metric could not fail a build.
                            #
                            # Enforcement is opt-in via --baseline-tolerance so
                            # that no existing pipeline changes behaviour, and
                            # the violation is reported in the shape every
                            # consumer already renders (`max` against a
                            # numeric limit) rather than a new threshold_type
                            # that cli/errors.py would print as "below".
                            if (
                                baseline_tolerance is not None
                                and abs(pct_change) > baseline_tolerance
                            ):
                                logger.warning("%s - exceeds tolerance", log_msg)
                                all_violations.append(
                                    ThresholdViolation(
                                        metric=f"{m_name}:baseline_deviation_pct",
                                        column=col,
                                        value=round(abs(pct_change), 4),
                                        threshold_type="max",
                                        threshold=baseline_tolerance,
                                    )
                                )
                                if exit_code in (
                                    ExitCode.SUCCESS,
                                    ExitCode.PARTIAL_SUCCESS,
                                ):
                                    exit_code = ExitCode.THRESHOLD_VIOLATION
                            else:
                                logger.info(log_msg)
                        except (ValueError, TypeError):
                            pass

            if store_results:
                import hashlib
                import uuid
                from datetime import datetime, timezone

                # Generate a rough hash of the active configuration to detect changes
                # In a real scenario, this should be deterministic canonical JSON/YAML
                config_repr = str([t.model_dump_json() for t in cfg.analysis_tasks])
                # usedforsecurity=False: this is a change-detection
                # fingerprint, not a security digest, and a bare hashlib.md5()
                # raises ValueError on a FIPS-enabled interpreter - which would
                # take down --store-results on a compliant host.
                config_hash = hashlib.md5(
                    config_repr.encode("utf-8"), usedforsecurity=False
                ).hexdigest()

                # Determine status string.
                #
                # This tested three of the ten ExitCode values and defaulted
                # everything else to "success", so six failure modes were
                # recorded as successful runs. Verified end-to-end: a config
                # whose data source did not exist exited 2 (DATA_ERROR) and
                # stored `status='success'`. Enumerated rather than defaulted,
                # so a new exit code shows up as "unknown" instead of "success".
                status_str = RUN_STATUS_BY_EXIT_CODE.get(exit_code, "unknown")

                run_id = str(uuid.uuid4())
                timestamp = datetime.now(timezone.utc)

                run_model = HistoricalRun(
                    run_id=run_id,
                    timestamp=timestamp,
                    config_hash=config_hash,
                    status=status_str,
                    # Declared on the model and given a column in the schema,
                    # but never passed - every stored run had duration_ms NULL.
                    # The value is computed four lines below this block for
                    # `health.record_run_complete`.
                    duration_ms=int((time.perf_counter() - run_started_at) * 1000),
                    metadata={"project_name": "default", "environment": "local"},
                )

                # `HistoricalMetricResult.passed` defaults to True and was never
                # set, so every row in the history said the metric passed -
                # including a column_null_percentage of 25.0 against `max: 0`.
                # Keyed on (metric, column) because ThresholdViolation carries
                # no task name; two tasks sharing a metric and column would both
                # be marked failed, which is the safe direction to be wrong in.
                violated = {(v.metric, v.column) for v in all_violations}

                metric_results = []
                for record in all_records:
                    # Skip error records
                    if is_error_record(record):
                        continue
                    if record.get("metric") in (
                        "DATASOURCE_ERROR",
                        "TASK_CONFIG_ERROR",
                    ):
                        continue

                    # Convert value to native types if possible
                    val = record.get("value")
                    val_float: float | None = None
                    val_str: str | None = None

                    if isinstance(val, (int, float)) and not isinstance(val, bool):
                        val_float = float(val)
                    elif val is not None and hasattr(val, "item"):  # numpy types
                        native_value = val.item()
                        try:
                            val_float = float(native_value)
                        except (ValueError, TypeError):
                            val_str = str(native_value)
                    else:
                        val_str = str(val)

                    metric_results.append(
                        HistoricalMetricResult(
                            run_id=run_id,
                            source_name=record.get("task_name", "unknown"),
                            metric_name=record.get("metric", "unknown"),
                            column_name=record.get("column"),
                            metric_value=val_float,
                            metric_value_str=val_str,
                            attributes={"scope": record.get("scope") or "global"},
                            passed=(
                                record.get("metric"),
                                record.get("column"),
                            )
                            not in violated,
                        )
                    )

                store.save_run(run_model, metric_results)
                logger.info(
                    f"Persisted {len(metric_results)} metric results to {db_path}"
                )

        except Exception as e:
            logger.error(f"History operation failed: {e}")

    health.record_run_complete(
        duration_ms=(time.perf_counter() - run_started_at) * 1000,
        success=exit_code == ExitCode.SUCCESS,
    )

    if stream_output_path:
        # Ensure parent directory exists
        stream_output_path.parent.mkdir(parents=True, exist_ok=True)
        # Write to parquet using streaming sink
        df.lazy().sink_parquet(stream_output_path)
        # Return empty DataFrame to mimic streaming behavior (reduce memory usage in caller)
        return pl.DataFrame(), exit_code, all_violations

    return df, exit_code, all_violations
