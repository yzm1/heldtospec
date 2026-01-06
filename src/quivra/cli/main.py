# src/quivra/cli/main.py

import argparse
import sys
from concurrent.futures import Executor, ThreadPoolExecutor
from pathlib import Path
from typing import (  # Keep List for Pydantic compatibility if needed elsewhere
    Any,
    Iterator,
    Optional,
    Set,
)
from typing import List as TypingList

import polars as pl
import yaml
from pydantic import ValidationError as PydanticValidationError
from rich.console import Console
from rich.table import Table
from tabulate import tabulate

from .. import registry
from ..cancellation import CancellationToken
from ..capabilities import ScopeCapability
from ..config import AnalysisTask, RootConfig
from ..config.utils import substitute_env_vars
from ..dag import build_dataset
from ..dry_run import DryRunConfig, DryRunExecutor, DryRunLevel, ExecutionPlan
from ..errors import ConfigError, ExitCode, MetricError, QuivraError
from ..evaluator import (
    ThresholdViolation,
    check_thresholds,
    run_analysis_task,
    yield_analysis_task_results,
)
from ..log import logger
from ..metric_loader import discover_and_load_all_metrics
from ..progress import ProgressCallback
from ..scopes.strategies import get_scope
from ..timeout import TimeoutContext
from ..validation.converter import convert_to_report
from ..validation.formatters import (
    JsonFormatter,
    JunitFormatter,
    ValidationFormatter,
    YamlFormatter,
)
from ..validator import validate_config
from .contract import lint_contract, register_contract_commands, verify_contract
from .diff import handle_diff_command, register_diff_commands
from .errors import format_config_error, format_data_error, print_error
from .generate import handle_generate_command, register_generate_commands
from .help_text import (
    DESCRIPTION,
    EPILOG,
    HELP_BUILD_CONFIG,
    HELP_CONFIG,
    HELP_FORMAT,
    HELP_LIST_METRICS,
    HELP_NO_CACHE,
    HELP_OUT,
    HELP_VALIDATE,
)
from .lineage import handle_lineage_command, register_lineage_commands
from .log import configure_logging
from .migrate import migrate_config
from .output import OutputFormat, output_results, stream_results_to_parquet
from .profile import handle_profile_command, register_profile_commands
from .progress_adapter import RichProgressAdapter, SimpleProgressPrinter
from .signals import SignalHandler
from .watch import learn_baselines, register_watch_commands, run_detection, show_status

# Builder is implemented and enabled (Phase 5).
BUILDER_AVAILABLE = True


def load_configs_from_paths(paths: list[Path]) -> RootConfig:
    if not paths:
        raise ConfigError("No configuration file paths provided.")
    loaded_cfgs: list[RootConfig] = []
    for p in paths:
        logger.info(f"Loading configuration from: {p}")
        if not p.is_file():
            raise ConfigError(f"Config file not found: {p}")
        try:
            yaml_content = p.read_text(encoding="utf-8")
            if not yaml_content.strip():
                logger.warning(f"Config file {p} is empty.")
                loaded_cfgs.append(RootConfig())
                continue

            # Substitute environment variables
            yaml_content = substitute_env_vars(yaml_content)

            data = yaml.safe_load(yaml_content)
            loaded_cfgs.append(
                RootConfig() if data is None else RootConfig.model_validate(data)
            )
        except (yaml.YAMLError, PydanticValidationError, Exception) as e:
            raise ConfigError(
                f"Error loading/validating {p} ({type(e).__name__}): {e}"
            ) from e
    if not loaded_cfgs:
        return RootConfig()
    return RootConfig.merge(*loaded_cfgs) if len(loaded_cfgs) > 1 else loaded_cfgs[0]


from ..config.utils import get_all_metrics_from_task


def _validate_metric_capabilities(
    task_config: AnalysisTask, strategy_capabilities: set[ScopeCapability]
) -> None:
    for metric_name, _ in get_all_metrics_from_task(task_config):
        try:
            metric_obj = registry.metric(metric_name)
            original_metric_callable = getattr(metric_obj, "__wrapped__", metric_obj)
            required_caps = getattr(
                original_metric_callable, "requires_capabilities", None
            )

            if required_caps is None:
                logger.debug(
                    f"Metric '{metric_name}' in task '{task_config.name}' no 'requires_capabilities'. Skipping."
                )  # Debug level
                continue
            if not isinstance(required_caps, set):
                logger.error(
                    f"Metric '{metric_name}' 'requires_capabilities' not a set. Type: {type(required_caps)}."
                )
                continue
            if not required_caps.issubset(strategy_capabilities):
                missing_caps = required_caps - strategy_capabilities
                raise ConfigError(
                    f"Task '{task_config.name}': Metric '{metric_name}' needs { {str(c) for c in required_caps} } "
                    f"not fully by strategy '{task_config.data_view_strategy}' (provides { {str(c) for c in strategy_capabilities} }). "
                    f"Missing: { {str(c) for c in missing_caps} }."
                )
        except ConfigError as e:
            raise e
        except Exception as e:
            raise ConfigError(
                f"Error validating capabilities for metric '{metric_name}' in task '{task_config.name}': {e}"
            ) from e


def _print_execution_plan(plan: ExecutionPlan):
    console = Console()
    console.print(
        f"\n[bold green]Execution Plan[/bold green] ({plan.metric_count} metrics to compute)"
    )

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("Step ID")
    table.add_column("Type")
    table.add_column("Description")
    table.add_column("Depends On")

    for step in plan.steps:
        deps = ", ".join(step.depends_on) if step.depends_on else "-"
        table.add_row(step.id, step.type, step.description, deps)

    console.print(table)

    if not plan.valid:
        console.print(
            "\n[bold red]Plan is invalid due to validation errors.[/bold red]"
        )


def run_pipeline(
    cfg: RootConfig,
    validate_only: bool = False,
    stream_output_path: Path | None = None,
    cancellation_token: CancellationToken | None = None,
    timeout_ctx: TimeoutContext | None = None,
    executor: Executor | None = None,
) -> tuple[pl.DataFrame, int, list[ThresholdViolation]]:
    """Run the pipeline and return (results_df, exit_code, violations)."""
    data_sources_cache: dict[str, pl.LazyFrame] = {}
    pipeline_exit_code = ExitCode.SUCCESS  # Track highest severity exit code

    # Check for early cancellation
    if cancellation_token is not None:
        cancellation_token.raise_if_cancelled()

    logger.info("Building data sources...")
    if not cfg.data_sources:
        logger.warning("No data sources defined.")
    for ds_def in cfg.data_sources or []:
        # Check cancellation/timeout
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()
        if timeout_ctx is not None:
            timeout_ctx.check()

        try:
            # Pass cancellation/timeout to build_dataset if it supports it (future)
            # For now, we just check before starting each source
            data_sources_cache[ds_def.name] = build_dataset(ds_def, executor=executor)
        except QuivraError as e:
            logger.error(f"Failed to build data source '{ds_def.name}': {e}.")
        except Exception as e:
            logger.error(
                f"Unexpected error building DS '{ds_def.name}': {e}.", exc_info=True
            )

    logger.info("Validating AnalysisTask configurations and metric compatibility...")
    for task_config in cfg.analysis_tasks or []:
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()

        if task_config.data_source_name not in data_sources_cache:
            msg = f"DS '{task_config.data_source_name}' for Task '{task_config.name}' unavailable."
            if validate_only:
                raise ConfigError(msg)
            logger.error(msg + " Task will be skipped.")
            continue
        input_df_val = data_sources_cache[task_config.data_source_name]
        avail_cols = input_df_val.collect_schema().names()
        try:
            scope = get_scope(task_config.scope)
            _ = scope.get_validated_options(task_config, avail_cols)
            _validate_metric_capabilities(task_config, scope.provides_capabilities)
            logger.info(
                f"Task '{task_config.name}' (scope: '{task_config.scope}') validated."
            )
        except ConfigError as e:  # Catch config errors from scope or metric validation
            error_msg = f"Validation failed for Task '{task_config.name}': {e}"
            logger.error(error_msg)  # Log error
            if validate_only:
                raise  # Re-raise if only validating to stop the process
            # If not validate_only, the task will be skipped later.
        except Exception as e:  # Catch other unexpected validation errors
            error_msg = (
                f"Unexpected validation error for Task '{task_config.name}': {e}"
            )
            logger.error(error_msg, exc_info=True)
            if validate_only:
                raise ConfigError(error_msg) from e

    if validate_only:
        logger.info(
            "Configuration, data sources, and analysis tasks validated successfully. No execution requested."
        )
        return pl.DataFrame(), ExitCode.SUCCESS, []

    all_results: list[dict[str, Any]] = []
    all_violations: list[ThresholdViolation] = []
    logger.info("Running analysis tasks...")
    if not cfg.analysis_tasks:
        logger.warning("No analysis tasks for execution.")

    if stream_output_path:
        logger.info(f"Streaming results to {stream_output_path}...")

        def result_generator() -> Iterator[dict[str, Any]]:
            nonlocal pipeline_exit_code

            # Setup progress bar for streaming
            total_tasks = len(cfg.analysis_tasks or [])
            progress_adapter = None

            # Try to use Rich progress if available (and not disabled by config/env)
            try:
                from rich.progress import (
                    BarColumn,
                    Progress,
                    SpinnerColumn,
                    TaskProgressColumn,
                    TextColumn,
                )

                # We create a progress context here
                with Progress(
                    SpinnerColumn(),
                    TextColumn("[progress.description]{task.description}"),
                    BarColumn(),
                    TaskProgressColumn(),
                    transient=True,
                ) as progress:
                    progress_adapter = RichProgressAdapter(
                        progress, "Running tasks", total=total_tasks
                    )

                    for idx, task_config in enumerate(cfg.analysis_tasks or []):
                        # Check cancellation/timeout
                        if cancellation_token is not None:
                            cancellation_token.raise_if_cancelled()
                        if timeout_ctx is not None:
                            timeout_ctx.check()

                        task_name, ds_name, strat_name = (
                            task_config.name,
                            task_config.data_source_name,
                            task_config.data_view_strategy,
                        )

                        # Update progress description
                        progress.update(
                            progress_adapter._task_id, description=f"Task: {task_name}"
                        )  # type: ignore

                        if ds_name not in data_sources_cache:
                            logger.error(
                                f"DS '{ds_name}' for task '{task_name}' unavailable. Skipping."
                            )
                            yield {
                                "analysis_task": task_name,
                                "metric": "DATASOURCE_ERROR",
                                "value": f"DS '{ds_name}' unavailable",
                            }
                            continue

                        df_input = data_sources_cache[ds_name]
                        avail_cols = df_input.collect_schema().names()

                        try:
                            strategy = get_view_strategy_instance(strat_name)
                            val_strat_opts = strategy.get_validated_options(
                                task_config, avail_cols
                            )
                            _validate_metric_capabilities(
                                task_config, strategy.provides_capabilities
                            )

                            iterator = strategy.generate_slices(
                                df_input, task_config, val_strat_opts
                            )

                            for res in yield_analysis_task_results(
                                task_config,
                                iterator,
                                data_sources_cache,
                                cancellation_token=cancellation_token,
                                timeout_ctx=timeout_ctx,
                                executor=executor,
                            ):
                                res["analysis_task"] = task_name

                                value_str = str(res.get("value", ""))
                                if value_str.startswith("ERROR:") or res.get(
                                    "metric"
                                ) in (
                                    "EVALUATOR_SETUP_ERROR",
                                    "SLICE_EVALUATION_ERROR",
                                ):
                                    if pipeline_exit_code < ExitCode.METRIC_ERROR:
                                        pipeline_exit_code = ExitCode.METRIC_ERROR

                                # Check thresholds
                                violations = check_thresholds(
                                    [res],
                                    task_config.thresholds,
                                    task_config.column_thresholds,
                                )
                                if violations:
                                    if (
                                        pipeline_exit_code
                                        < ExitCode.THRESHOLD_VIOLATION
                                    ):
                                        pipeline_exit_code = (
                                            ExitCode.THRESHOLD_VIOLATION
                                        )
                                    for v in violations:
                                        logger.error(
                                            f"Threshold violation: {v.metric} on {v.column}: {v.value} {v.threshold_type} {v.threshold}"
                                        )

                                yield res

                            logger.info(f"Task '{task_name}' completed.")

                            # Update task progress
                            progress_adapter.callback(idx + 1, total_tasks)

                        except ConfigError as e:
                            logger.error(
                                f"Configuration error executing Task '{task_name}': {e}. Skipping task."
                            )
                            yield {
                                "analysis_task": task_name,
                                "metric": "TASK_CONFIG_ERROR",
                                "value": str(e),
                            }
                        except QuivraError as e:
                            logger.error(f"Execution error for Task '{task_name}': {e}")
                            yield {
                                "analysis_task": task_name,
                                "metric": "TASK_EXECUTION_ERROR",
                                "value": str(e),
                            }
                        except Exception as e:
                            logger.error(
                                f"Unexpected error for Task '{task_name}': {e}",
                                exc_info=True,
                            )
                            yield {
                                "analysis_task": task_name,
                                "metric": "UNEXPECTED_TASK_ERROR",
                                "value": str(e),
                            }
            except ImportError:
                # Fallback for when Rich is not available or import fails
                for idx, task_config in enumerate(cfg.analysis_tasks or []):
                    # Check cancellation/timeout
                    if cancellation_token is not None:
                        cancellation_token.raise_if_cancelled()
                    if timeout_ctx is not None:
                        timeout_ctx.check()

                    task_name, ds_name, strat_name = (
                        task_config.name,
                        task_config.data_source_name,
                        task_config.data_view_strategy,
                    )

                    if ds_name not in data_sources_cache:
                        logger.error(
                            f"DS '{ds_name}' for task '{task_name}' unavailable. Skipping."
                        )
                        yield {
                            "analysis_task": task_name,
                            "metric": "DATASOURCE_ERROR",
                            "value": f"DS '{ds_name}' unavailable",
                        }
                        continue

                    df_input = data_sources_cache[ds_name]
                    avail_cols = df_input.collect_schema().names()

                    try:
                        strategy = get_view_strategy_instance(strat_name)
                        val_strat_opts = strategy.get_validated_options(
                            task_config, avail_cols
                        )
                        _validate_metric_capabilities(
                            task_config, strategy.provides_capabilities
                        )

                        iterator = strategy.generate_slices(
                            df_input, task_config, val_strat_opts
                        )

                        for res in yield_analysis_task_results(
                            task_config,
                            iterator,
                            data_sources_cache,
                            cancellation_token=cancellation_token,
                            timeout_ctx=timeout_ctx,
                            executor=executor,
                        ):
                            res["analysis_task"] = task_name

                            value_str = str(res.get("value", ""))
                            if value_str.startswith("ERROR:") or res.get("metric") in (
                                "EVALUATOR_SETUP_ERROR",
                                "SLICE_EVALUATION_ERROR",
                            ):
                                if pipeline_exit_code < ExitCode.METRIC_ERROR:
                                    pipeline_exit_code = ExitCode.METRIC_ERROR

                            # Check thresholds
                            violations = check_thresholds(
                                [res],
                                task_config.thresholds,
                                task_config.column_thresholds,
                            )
                            if violations:
                                if pipeline_exit_code < ExitCode.THRESHOLD_VIOLATION:
                                    pipeline_exit_code = ExitCode.THRESHOLD_VIOLATION
                                for v in violations:
                                    logger.error(
                                        f"Threshold violation: {v.metric} on {v.column}: {v.value} {v.threshold_type} {v.threshold}"
                                    )

                            yield res

                        logger.info(f"Task '{task_name}' completed.")

                    except ConfigError as e:
                        logger.error(
                            f"Configuration error executing Task '{task_name}': {e}. Skipping task."
                        )
                        yield {
                            "analysis_task": task_name,
                            "metric": "TASK_CONFIG_ERROR",
                            "value": str(e),
                        }
                    except QuivraError as e:
                        logger.error(f"Execution error for Task '{task_name}': {e}")
                        yield {
                            "analysis_task": task_name,
                            "metric": "TASK_EXECUTION_ERROR",
                            "value": str(e),
                        }
                    except Exception as e:
                        logger.error(
                            f"Unexpected error for Task '{task_name}': {e}",
                            exc_info=True,
                        )
                        yield {
                            "analysis_task": task_name,
                            "metric": "UNEXPECTED_TASK_ERROR",
                            "value": str(e),
                        }

        try:
            stream_results_to_parquet(result_generator(), stream_output_path)
            logger.info(f"Streaming completed to {stream_output_path}")
            return pl.DataFrame(), pipeline_exit_code
        except Exception as e:
            logger.error(f"Streaming failed: {e}", exc_info=True)
            return pl.DataFrame(), ExitCode.UNEXPECTED_ERROR

    # Non-streaming execution
    # Setup progress bar
    total_tasks = len(cfg.analysis_tasks or [])

    # Try to use Rich progress if available
    try:
        from rich.progress import (
            BarColumn,
            Progress,
            SpinnerColumn,
            TaskProgressColumn,
            TextColumn,
        )

        progress_ctx = Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            transient=True,
        )
    except ImportError:
        progress_ctx = None

    # Helper to run tasks with or without progress context
    def run_tasks_with_progress(progress: Any = None):
        nonlocal pipeline_exit_code

        progress_adapter = None
        if progress:
            progress_adapter = RichProgressAdapter(
                progress, "Running tasks", total=total_tasks
            )

        for idx, task_config in enumerate(cfg.analysis_tasks or []):
            # Check cancellation/timeout
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()
            if timeout_ctx is not None:
                timeout_ctx.check()

            task_name, ds_name, strat_name = (
                task_config.name,
                task_config.data_source_name,
                task_config.scope,
            )

            if progress and progress_adapter and progress_adapter._task_id is not None:
                progress.update(
                    progress_adapter._task_id, description=f"Task: {task_name}"
                )

            logger.info(
                f"Starting Task {idx + 1}/{len(cfg.analysis_tasks or [])}: '{task_name}' on '{ds_name}' via '{strat_name}'"
            )
            if ds_name not in data_sources_cache:
                logger.error(
                    f"DS '{ds_name}' for task '{task_name}' unavailable. Skipping."
                )
                all_results.append(
                    {
                        "analysis_task": task_name,
                        "metric": "DATASOURCE_ERROR",
                        "value": f"DS '{ds_name}' unavailable",
                    }
                )
                continue

            df_input = data_sources_cache[ds_name]
            avail_cols = df_input.collect_schema().names()

            try:
                scope = get_scope(strat_name)
                # It's good practice to re-validate before execution, even if validate_only was run.
                # This catches issues if the state changed or if validate_only was skipped.
                val_scopes_opts = scope.get_validated_options(task_config, avail_cols)
                _validate_metric_capabilities(task_config, scope.provides_capabilities)

                iterator = scope.generate_slices(df_input, task_config, val_scopes_opts)

                # Pass progress callback if available
                # For now we don't have a slice-level progress bar in the main view,
                # but we could add one

                task_res, task_exit_code, task_violations = run_analysis_task(
                    task_config,
                    df_input,
                    iterator,
                    data_sources_cache,
                    cancellation_token=cancellation_token,
                    timeout_ctx=timeout_ctx,
                    executor=executor,
                )
                # Track the highest severity exit code
                if task_exit_code > pipeline_exit_code:
                    pipeline_exit_code = task_exit_code

                all_violations.extend(task_violations)

                for r in task_res:
                    r["analysis_task"] = task_name
                all_results.extend(task_res)
                logger.info(
                    f"Task '{task_name}' completed. Added {len(task_res)} results."
                )

                if progress_adapter:
                    progress_adapter.callback(idx + 1, total_tasks)

            except ConfigError as e:  # Catch config errors from strategy or metric validation during execution attempt
                logger.error(
                    f"Configuration error executing Task '{task_name}': {e}. Skipping task."
                )
                all_results.append(
                    {
                        "analysis_task": task_name,
                        "metric": "TASK_CONFIG_ERROR",
                        "value": str(e),
                    }
                )
            except QuivraError as e:
                logger.error(f"Execution error for Task '{task_name}': {e}")
                all_results.append(
                    {
                        "analysis_task": task_name,
                        "metric": "TASK_EXECUTION_ERROR",
                        "value": str(e),
                    }
                )
            except Exception as e:
                logger.error(
                    f"Unexpected error for Task '{task_name}': {e}", exc_info=True
                )
                all_results.append(
                    {
                        "analysis_task": task_name,
                        "metric": "UNEXPECTED_TASK_ERROR",
                        "value": str(e),
                    }
                )

    if progress_ctx:
        with progress_ctx:
            run_tasks_with_progress(progress_ctx)
    else:
        run_tasks_with_progress(None)

    if not all_results and cfg.analysis_tasks:
        logger.warning("Pipeline run: no results generated.")
    elif not all_results:
        logger.info("Pipeline run: no results (no tasks defined/run).")

    results_df = pl.DataFrame(all_results) if all_results else pl.DataFrame()
    return results_df, pipeline_exit_code, all_violations


def _format_parameters(schema: dict[str, Any] | None) -> str:
    """Format parameters schema for display.

    Args:
        schema: Parameter schema dictionary or None

    Returns:
        Formatted string describing parameters
    """
    if not schema:
        return "[dim]None[/dim]"

    params = []
    for name, spec in schema.items():
        required = spec.get("required", False)
        param_type = spec["type"].__name__
        if required:
            params.append(f"{name} ({param_type}, required)")
        else:
            default = spec.get("default", "?")
            params.append(f"{name} ({param_type}, default={default})")

    return ", ".join(params)


def _print_available_metrics() -> None:
    """Print all registered metrics with rich formatting."""
    logger.info("Listing available metrics...")
    all_metadata = registry.get_all_metadata()

    if not all_metadata:
        console = Console()
        console.print("\n[yellow]No metrics registered.[/yellow]\n")
        return

    # Use a wider console width so column headers like "Capabilities" don't get
    # truncated in captured/non-interactive output.
    console = Console(width=120)
    console.print("\n[bold cyan]🏹 Quivra Metrics[/bold cyan]")
    console.print("=" * 70)

    # Create a rich table
    table = Table(show_header=True, header_style="bold magenta", show_lines=True)
    table.add_column("Metric Name", style="cyan", no_wrap=True)
    table.add_column("Description", style="white")
    table.add_column("Parameters", style="yellow")
    table.add_column("Capabilities", style="dim")

    # Sort metrics by name
    for name in sorted(all_metadata.keys()):
        metadata = all_metadata[name]
        metric_call = metadata.callable
        orig_item = getattr(metric_call, "__wrapped__", metric_call)

        # Use description from metadata (already has fallback logic in register decorator)
        description = metadata.description

        # Format parameter schema
        params_str = _format_parameters(metadata.parameters)

        # Get required capabilities
        req_caps = getattr(orig_item, "requires_capabilities", None)
        if req_caps and isinstance(req_caps, set):
            caps_str = ", ".join(sorted([str(c.name) for c in req_caps]))
        else:
            caps_str = "None"

        table.add_row(name, description, params_str, caps_str)

    console.print(table)
    console.print(f"\n[dim]Total: {len(all_metadata)} metrics[/dim]\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="quivra",
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    exec_group = parser.add_argument_group("Execution")
    exec_group.add_argument(
        "-c",
        "--config",
        action="append",
        type=Path,
        help=HELP_CONFIG,
    )
    exec_group.add_argument(
        "--out",
        type=Path,
        help=HELP_OUT,
    )
    exec_group.add_argument(
        "--stream",
        type=Path,
        help="Stream results to Parquet file.",
    )
    exec_group.add_argument(
        "--format",
        choices=["markdown", "json", "csv", "parquet", "yaml", "junit"],
        default="markdown",
        help=HELP_FORMAT,
    )
    exec_group.add_argument(
        "--validate",
        "--dry-run",
        dest="validate_only",
        action="store_true",
        help=HELP_VALIDATE,
    )
    exec_group.add_argument(
        "--plan",
        action="store_true",
        help="Generate an execution plan without running analysis.",
    )
    exec_group.add_argument(
        "--no-cache",
        action="store_true",
        help=HELP_NO_CACHE,
    )
    exec_group.add_argument(
        "--timeout",
        type=float,
        help="Global timeout for the pipeline execution in seconds.",
    )
    exec_group.add_argument(
        "-j",
        "--workers",
        type=int,
        default=1,
        help="Number of parallel workers for ingestion and evaluation (default: 1).",
    )
    util_group = parser.add_argument_group("Utility")
    util_group.add_argument(
        "--list-metrics",
        action="store_true",
        help=HELP_LIST_METRICS,
    )
    util_group.add_argument(
        "--build-config",
        type=Path,
        nargs="?",
        const=True,
        help=HELP_BUILD_CONFIG,
    )
    util_group.add_argument(
        "--migrate-config",
        type=Path,
        help="Migrate a configuration file to the latest version.",
    )
    util_group.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        default=None,
    )
    util_group.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase output verbosity (-v, -vv)",
    )
    util_group.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Supress output unless error occurs",
    )
    util_group.add_argument("--version", action="version", version="%(prog)s 0.2.0")

    # Subcommands
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    register_contract_commands(subparsers)
    register_watch_commands(subparsers)
    register_lineage_commands(subparsers)
    register_generate_commands(subparsers)
    register_diff_commands(subparsers)
    register_profile_commands(subparsers)

    args = parser.parse_args()

    configure_logging(
        verbosity=args.verbose, quiet=args.quiet, level_name=args.log_level
    )

    # Handle subcommands
    if hasattr(args, "command") and args.command == "contract":
        if args.contract_command == "lint":
            sys.exit(lint_contract(args.path))
        elif args.contract_command == "verify":
            sys.exit(verify_contract(args.contract_path, args.data_path))

    if hasattr(args, "command") and args.command == "watch":
        if args.watch_command == "learn":
            learn_baselines(args)
            sys.exit(0)
        elif args.watch_command == "status":
            show_status(args)
            sys.exit(0)
        elif args.watch_command == "run":
            run_detection(args)
            # run_detection exits internally

    if hasattr(args, "command") and args.command == "lineage":
        handle_lineage_command(args)
        sys.exit(0)

    if hasattr(args, "command") and args.command == "generate":
        handle_generate_command(args)
        sys.exit(0)

    if hasattr(args, "command") and args.command == "diff":
        handle_diff_command(args)
        sys.exit(0)

    if hasattr(args, "command") and args.command == "profile":
        handle_profile_command(args)
        sys.exit(0)

    if args.migrate_config:
        exit_code = migrate_config(args.migrate_config, dry_run=args.validate_only)
        sys.exit(exit_code)

    # Handle --no-cache flag by setting environment variable
    if args.no_cache:
        import os

        os.environ["QUIVRA_FILE_CACHE_SIZE"] = "0"
        logger.info("File caching disabled (--no-cache)")

    final_config: RootConfig | None = None
    if args.config:
        try:
            final_config = load_configs_from_paths(args.config)
        except QuivraError as e:
            logger.critical(f"Config Error: {e}")
            error = format_config_error(
                message=str(e),
                config_path=str(args.config[0]) if args.config else None,
            )
            print_error(error)
            sys.exit(ExitCode.CONFIG_ERROR)
        except Exception as e:
            logger.critical(f"Config load error: {e}", exc_info=True)
            error = format_config_error(
                message=f"Unexpected error loading configuration: {e}",
                config_path=str(args.config[0]) if args.config else None,
                suggestion="Check YAML syntax and file encoding",
            )
            print_error(error)
            sys.exit(ExitCode.CONFIG_ERROR)
    else:
        if not (args.list_metrics or args.build_config or args.migrate_config):
            parser.error("-c/--config required for pipeline execution.")
        final_config = RootConfig()

    discover_and_load_all_metrics(current_config=final_config)
    if args.list_metrics:
        _print_available_metrics()
        sys.exit(0)

    if args.validate_only or args.plan:
        if not final_config.data_sources and not final_config.analysis_tasks:
            pass

        dry_run_level = DryRunLevel.PLAN if args.plan else DryRunLevel.PLAN
        # Defaulting both to PLAN level for now to ensure metrics are checked,
        # as validate_config used to check metrics too.

        executor = DryRunExecutor(final_config, DryRunConfig(level=dry_run_level))
        plan = executor.create_plan()

        if args.plan and args.format == "markdown":
            _print_execution_plan(plan)

        # Create ValidationResult for formatters/exit code
        from ..validation.models import ValidationResult, ValidationSummary

        status = "passed" if plan.valid else "failed"
        result = ValidationResult(
            summary=ValidationSummary(
                status=status,
                total_metrics=plan.metric_count,
                passed=plan.metric_count if plan.valid else 0,
                failed=len(plan.issues),
                skipped=0,
                error=0,
                duration_seconds=0.0,
            ),
            errors=plan.issues,
        )

        if args.format in ["json", "yaml", "junit"]:
            formatter: ValidationFormatter
            if args.format == "json":
                formatter = JsonFormatter()
            elif args.format == "yaml":
                formatter = YamlFormatter()
            elif args.format == "junit":
                formatter = JunitFormatter()

            if args.out:
                with open(args.out, "w") as f:
                    formatter.write(result, f)
            else:
                formatter.write(result, sys.stdout)
        elif args.format == "markdown":
            # For markdown/console output, we print issues if there are any
            # and we haven't already seen logs (DryRunExecutor parts might not log everything)
            if plan.issues:
                console = Console()
                console.print("\n[bold red]Validation Issues:[/bold red]")
                for issue in plan.issues:
                    console.print(f" - [{issue.severity.upper()}] {issue.message}")
                    if issue.suggestion:
                        console.print(
                            f"   Suggestion: {issue.suggestion}", style="italic dim"
                        )

        sys.exit(0 if plan.valid else 1)

    if args.build_config:
        if not BUILDER_AVAILABLE:
            logger.error("Builder is not yet available. Planned for v1.0 (Phase 5).")
            print(
                "\nERROR: Interactive builder is not yet implemented.",
                file=sys.stderr,
            )
            print(
                "It will be available in v1.0. For now, please write YAML configs manually.",
                file=sys.stderr,
            )
            sys.exit(1)

        from ..builder.interactive import run_interactive_builder

        # Handle case where flag is present but no path provided (const=True)
        builder_path = (
            args.build_config if isinstance(args.build_config, Path) else None
        )
        run_interactive_builder(builder_path)
        sys.exit(0)

    if not final_config:
        logger.critical("Config not loaded.")
        sys.exit(1)

    # Setup signal handling and timeout
    from ..cancellation import CancellationToken
    from ..timeout import TimeoutContext

    token = CancellationToken()
    with SignalHandler(token) as sig_handler:
        timeout_ctx = None
        if args.timeout:
            timeout_ctx = TimeoutContext(seconds=args.timeout)

        executor = None
        if args.workers > 1:
            executor = ThreadPoolExecutor(max_workers=args.workers)
            logger.info(f"Running with {args.workers} parallel workers.")

        try:
            logger.info("Starting Quivra pipeline...")
            results_df, exit_code, violations = run_pipeline(
                final_config,
                validate_only=args.validate_only,
                stream_output_path=args.stream,
                cancellation_token=sig_handler.token,
                timeout_ctx=timeout_ctx,
                executor=executor,
            )
            if args.validate_only:
                logger.info("Pipeline validation successful.")
                sys.exit(ExitCode.SUCCESS)

            if args.stream:
                if exit_code == ExitCode.SUCCESS:
                    logger.info(
                        f"Pipeline finished. Results streamed to {args.stream}."
                    )
                else:
                    logger.warning(
                        f"Pipeline finished with exit code {exit_code}. Results streamed to {args.stream}."
                    )
                sys.exit(exit_code)

            # Output results in requested format
            if results_df.is_empty():
                logger.info("Pipeline finished. No results.")
            else:
                logger.info(f"Outputting {results_df.height} results...")

                # 1. CLI Output (Legacy/Flag-based) or Validation Reports
                try:
                    if args.format in ["junit", "yaml"]:
                        val_result = convert_to_report(
                            results_df, violations, exit_code, config=final_config
                        )
                        formatter: ValidationFormatter
                        if args.format == "junit":
                            formatter = JunitFormatter()
                        else:
                            formatter = YamlFormatter()

                        if args.out:
                            with open(args.out, "w") as f:
                                formatter.write(val_result, f)
                        else:
                            formatter.write(val_result, sys.stdout)
                    else:
                        output_format = OutputFormat(args.format)
                        output_results(results_df, output_format, args.out)
                except Exception as e:
                    logger.error(f"Failed to write output: {e}", exc_info=True)
                    error = format_data_error(
                        message=f"Failed to write output: {e}",
                        data_source=str(args.out) if args.out else "stdout",
                        suggestion="Check file path and write permissions",
                    )
                    print_error(error)
                    sys.exit(ExitCode.DATA_ERROR)

                # 2. Configured Outputs (New Plugin System)
                if final_config.outputs:
                    from ..output.registry import output_registry

                    # Wrap results for protocol
                    class ResultWrapper:
                        def __init__(self, df, passed, violations):
                            self.results = df
                            self.passed = passed
                            self.violations = violations

                    passed = exit_code == ExitCode.SUCCESS
                    result_obj = ResultWrapper(results_df, passed, violations)

                    for out_cfg in final_config.outputs:
                        out_type = out_cfg.get("type")
                        if not out_type:
                            continue
                        try:
                            plugin_cls = output_registry.get(out_type)
                            plugin = plugin_cls()
                            plugin.write(result_obj, out_cfg)
                        except Exception as e:
                            logger.error(f"Configured output '{out_type}' failed: {e}")

            # Exit with the appropriate code from the pipeline
            if exit_code != ExitCode.SUCCESS:
                if exit_code == ExitCode.METRIC_ERROR:
                    logger.warning("Pipeline completed with metric execution errors.")
                elif exit_code == ExitCode.THRESHOLD_VIOLATION:
                    logger.warning("Pipeline completed with threshold violations.")
            sys.exit(exit_code)
        except QuivraError as e:
            logger.critical(f"Quivra Error: {e}")
            error = format_config_error(
                message=str(e),
                suggestion="Check your configuration file",
            )
            print_error(error)
            sys.exit(ExitCode.CONFIG_ERROR)
        except Exception as e:
            logger.critical(f"Unexpected critical error: {e}", exc_info=True)
            error = format_config_error(
                message=f"Unexpected error: {e}",
                suggestion="This may be a bug. Please report it with the log output.",
            )
            print_error(error)
            sys.exit(ExitCode.UNEXPECTED_ERROR)
        finally:
            if executor:
                executor.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    main()
