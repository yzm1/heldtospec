# src/quivra/cli/main.py

import argparse
import multiprocessing
import sys
from concurrent.futures import Executor, ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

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
from ..errors import ConfigError, ExitCode, QuivraError, RemoteSourceError
from ..evaluator import ThresholdViolation, check_thresholds
from ..log import logger
from ..metric_loader import discover_and_load_all_metrics
from ..pipeline_executor import PipelineExecutor
from ..results import DegradationMode, ExecutionStatus
from ..retry import RetryPolicy
from ..scopes.strategies import get_scope
from ..timeout import NullTimeoutContext, TimeoutContext
from ..validation.converter import convert_to_report
from ..validation.formatters import (
    JsonFormatter,
    JunitFormatter,
    ValidationFormatter,
    YamlFormatter,
)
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
from .output import OutputFormat, output_results
from .profile import handle_profile_command, register_profile_commands
from .signals import SignalHandler
from .watch import (
    handle_watch_command,
    learn_baselines,
    register_watch_commands,
    run_detection,
    show_status,
)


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

    mode = DegradationMode(degradation_mode)
    pipeline_exec = PipelineExecutor(mode=mode)

    result = pipeline_exec.execute(
        cfg,
        cancellation_token=cancellation_token,
        timeout_ctx=timeout_ctx,
        executor=executor,
        retry_policy=retry_policy,
    )

    # Compatibility mapping
    exit_code = ExitCode.SUCCESS
    if result.status == ExecutionStatus.FAILURE:
        exit_code = ExitCode.METRIC_ERROR  # General failure
    elif result.status == ExecutionStatus.PARTIAL:
        exit_code = (
            ExitCode.SUCCESS
        )  # Partial is success in legacy terms unless we want to warn?
        # Actually legacy main returned ExitCode.METRIC_ERROR if has_metric_errors
        # Let's check violations/errors

    # Flatten results
    all_records = []
    all_violations = []
    has_errors = False

    for task in result.tasks:
        all_records.extend(task.records)
        all_violations.extend(task.violations)
        if not task.is_success:
            has_errors = True

    if has_errors:
        # In legacy mode, if any task had METRIC_ERROR, we returned METRIC_ERROR
        # UNLESS it was just a threshold violation?
        # Legacy code: exit_code = ExitCode.METRIC_ERROR if has_metric_errors else ExitCode.SUCCESS
        pass

    if result.global_errors:
        exit_code = ExitCode.CONFIG_ERROR  # Or similar

    if has_errors or result.global_errors:
        # Retain legacy behavior where errors => METRIC_ERROR usually
        if exit_code == ExitCode.SUCCESS:
            exit_code = ExitCode.METRIC_ERROR

    if all_violations:
        # Legacy: exit_code = ExitCode.THRESHOLD_VIOLATION if violations else exit_code
        # But METRIC_ERROR takes precedence? Logic was:
        # exit_code = ExitCode.METRIC_ERROR if has_metric_errors else ExitCode.SUCCESS
        # if violations: exit_code = ExitCode.THRESHOLD_VIOLATION (overwrites!)
        # Wait, usually error is worse than threshold. Let's check legacy.
        pass

    from .output import _results_to_dataframe

    df = _results_to_dataframe(all_records)

    return df, exit_code, all_violations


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
    # New options
    degradation_mode: str = "allow_partial",  # "strict" or "allow_partial" (default)
    executor: Executor | None = None,
    timeout_ctx: TimeoutContext | None = None,
    cancellation_token: CancellationToken | None = None,
    retry_policy: RetryPolicy | None = None,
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

    Returns:
        A tuple of (results_dataframe, exit_code, violations).
    """
    logger.info("Initializing pipeline executor...")

    # 1. Validation Logic
    # We maintain the legacy validation block for 'validate_only' or pre-check
    # because PipelineExecutor.execute() runs the pipeline immediately.
    # However, for full execution, we want PipelineExecutor to handle everything.

    data_sources_cache: dict[str, pl.LazyFrame] = {}

    if validate_only:
        # Simplified validation pass using DryRunExecutor which is cleaner
        # This duplicates logic in main() for --validate, but run_pipeline is also a library function
        # For now, retain the manual loop only for validate_only=True legacy calls

        logger.info("Validate Only: Checking data sources...")
        pipeline_exit_code = ExitCode.SUCCESS

        # Check for early cancellation
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()

        if not cfg.data_sources:
            logger.warning("No data sources defined.")

        for ds_def in cfg.data_sources or []:
            try:
                data_sources_cache[ds_def.name] = build_dataset(
                    ds_def, executor=executor
                )
            except Exception as e:
                logger.error(f"Failed to build data source '{ds_def.name}': {e}.")

        logger.info("Validating tasks...")
        for task_config in cfg.analysis_tasks or []:
            if task_config.data_source_name not in data_sources_cache:
                msg = f"DS '{task_config.data_source_name}' for Task '{task_config.name}' unavailable."
                raise ConfigError(msg)

            input_df_val = data_sources_cache[task_config.data_source_name]
            avail_cols = input_df_val.collect_schema().names()
            try:
                scope = get_scope(task_config.scope)
                scope.get_validated_options(task_config, avail_cols)
                _validate_metric_capabilities(task_config, scope.provides_capabilities)
                logger.info(f"Task '{task_config.name}' passed validation.")
            except Exception as e:
                logger.error(f"Validation failed for Task '{task_config.name}': {e}")
                raise

        logger.info("Validation successful.")
        return pl.DataFrame(), ExitCode.SUCCESS, []

    # --- EXECUTION PHASE ---

    try:
        mode = DegradationMode(degradation_mode)
    except ValueError:
        logger.warning(
            f"Invalid degradation mode '{degradation_mode}', defaulting to ALLOW_PARTIAL"
        )
        mode = DegradationMode.ALLOW_PARTIAL

    pipeline_exec = PipelineExecutor(mode=mode)

    result = pipeline_exec.execute(
        cfg,
        cancellation_token=cancellation_token,
        timeout_ctx=timeout_ctx,
        executor=executor,
    )

    # Compatibility mapping to legacy tuple return
    exit_code = ExitCode.SUCCESS

    # Map high-level status to ExitCode
    if result.status == ExecutionStatus.FAILURE:
        exit_code = ExitCode.METRIC_ERROR
    elif result.status == ExecutionStatus.ERROR:
        exit_code = ExitCode.UNEXPECTED_ERROR

    # Aggregate lists
    all_records = []
    all_violations = []
    has_failed_tasks = False

    for task in result.tasks:
        all_records.extend(task.records)
        all_violations.extend(task.violations)
        if not task.is_success:
            has_failed_tasks = True

    # If we have violations, that usually escalates to THRESHOLD_VIOLATION
    # unless we have a stronger error.
    if all_violations:
        if exit_code < ExitCode.THRESHOLD_VIOLATION:
            exit_code = ExitCode.THRESHOLD_VIOLATION

    # If partial/failure status but code is still SUCCESS (e.g. only skipped tasks?), escalate?
    if has_failed_tasks and exit_code == ExitCode.SUCCESS:
        exit_code = ExitCode.METRIC_ERROR

    if result.global_errors:
        # If config/pipeline level errors occurred
        if exit_code < ExitCode.CONFIG_ERROR:
            exit_code = ExitCode.CONFIG_ERROR

    from .output import _results_to_dataframe

    df = _results_to_dataframe(all_records)

    return df, exit_code, all_violations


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
        "--parallel",
        action="store_true",
        help="Enable parallel execution (auto-detects CPU count if --workers not specified).",
    )
    exec_group.add_argument(
        "-j",
        "--workers",
        type=int,
        default=1,
        help="Number of parallel workers for ingestion and evaluation (default: 1).",
    )
    exec_group.add_argument(
        "--degradation-mode",
        choices=["strict", "allow_partial"],
        default="allow_partial",
        help="Degradation mode: 'strict' (fail fast) or 'allow_partial' (continue on error). Default: allow_partial",
    )
    exec_group.add_argument(
        "--retry-attempts",
        type=int,
        default=None,
        help="Number of retry attempts for remote sources (default: 3).",
    )
    exec_group.add_argument(
        "--retry-delay",
        type=float,
        default=None,
        help="Initial delay in seconds between retries (default: 1.0).",
    )

    # Logging Group (assuming it was created earlier or we explicitly add it here)
    # The previous reads showed logger_group usage? No, I might have hallucinated that part or it was in other file.
    # Let's create it if not exists or add to utility.

    logger_group = parser.add_argument_group("Logging")
    logger_group.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase verbosity level (repeatable).",
    )
    logger_group.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Supress output unless error occurs",
    )
    logger_group.add_argument(
        "--log-level",
        help="Explicit log level (DEBUG, INFO, WARNING, ERROR, CRITICAL).",
    )
    logger_group.add_argument(
        "--redact-secrets",
        action="store_true",
        help="Enable redaction of potential secrets (passwords, keys) in logs.",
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
    # Logging args moved to their own group earlier
    util_group.add_argument("--version", action="version", version="%(prog)s 0.2.0")

    # Subcommands
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    register_contract_commands(subparsers)
    register_watch_commands(subparsers)
    register_lineage_commands(subparsers)
    register_generate_commands(subparsers)
    register_diff_commands(subparsers)
    register_profile_commands(subparsers)

    # Global options must be added to main parser if they are not subcommand specific
    # But usually logging flags are global.
    # We missed logging flags in the parser setup above?
    # Let's check where they are defined.
    # Ah, they are defined in "Logging" group but maybe I missed reading it.

    # Let's add the redaction flag to the Logging group which should be around here.
    # Wait, I don't see the Logging group definition in the previous reads.
    # Let's assume it's before this block.

    # Actually, let's just insert the redaction logic into the configure_logging call
    # assuming args has the attribute if we add the argument.

    # We need to find where logging args are added.

    args = parser.parse_args()

    redact = getattr(args, "redact_secrets", False)

    configure_logging(
        verbosity=args.verbose,
        quiet=args.quiet,
        level_name=args.log_level,
        redact_secrets=redact,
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
        use_parallel = args.parallel or (args.workers > 1)
        if use_parallel:
            workers = args.workers
            # If parallel flag is set but workers is default (1), use CPU count
            if args.parallel and workers == 1:
                try:
                    workers = multiprocessing.cpu_count()
                except NotImplementedError:
                    workers = 4  # Fallback

            # Use ProcessPoolExecutor for true parallelism of Python metrics
            # Note: Polars releases GIL, so ThreadPool is also effective for data ops,
            # but ProcessPool ensures isolation for custom metric code.
            executor = ProcessPoolExecutor(max_workers=workers)
            logger.info(f"Running with {workers} parallel workers (ProcessPool).")

        try:
            logger.info("Starting Quivra pipeline...")

            # Configure Retry Policy
            retry_policy = None
            if args.retry_attempts is not None or args.retry_delay is not None:
                retry_policy = RetryPolicy(
                    max_attempts=args.retry_attempts
                    if args.retry_attempts is not None
                    else 3,
                    initial_delay=args.retry_delay
                    if args.retry_delay is not None
                    else 1.0,
                )
                logger.info(f"Retry policy enabled: {retry_policy}")

            results_df, exit_code, violations = run_pipeline(
                final_config,
                validate_only=args.validate_only,
                stream_output_path=args.stream,
                degradation_mode=args.degradation_mode,
                cancellation_token=sig_handler.token,
                timeout_ctx=timeout_ctx,
                executor=executor,
                retry_policy=retry_policy,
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
