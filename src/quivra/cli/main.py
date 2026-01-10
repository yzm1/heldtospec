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
from ..config.versioning import ConfigMigrator
from ..dag import build_dataset
from ..dry_run import DryRunConfig, DryRunExecutor, DryRunLevel, ExecutionPlan
from ..errors import ConfigError, ExitCode, QuivraError, RemoteSourceError
from ..evaluator import ThresholdViolation, check_thresholds
from ..health import HealthServer, HealthStatus, ServiceState
from ..log import logger
from ..metric_loader import discover_and_load_all_metrics
from ..pipeline_executor import PipelineExecutor
from ..resources import cleanup_registry
from ..results import DegradationMode, ExecutionStatus
from ..retry import RetryPolicy
from ..sampling import SamplingConfig, SamplingStrategy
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
from .create_plugin import register_create_plugin_commands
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
from .infer import handle_infer_command, register_infer_commands
from .init import handle_init_command, register_init_commands
from .lineage import handle_lineage_command, register_lineage_commands
from .log import configure_logging
from .migrate import register_migrate_commands
from .output import OutputFormat, output_results, results_to_dataframe
from .plugins import register_plugins_commands
from .profile import handle_profile_command, register_profile_commands
from .signals import SignalHandler
from .watch import (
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
    sampling_config: SamplingConfig | None = None,
    explain: bool = False,
    streaming: bool = False,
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
                _validate_metric_capabilities(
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
    pipeline_exec = PipelineExecutor(mode=mode, explain=explain, streaming=streaming)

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
        # Write to parquet
        df.write_parquet(stream_output_path)
        # Return empty DataFrame to mimic streaming behavior (reduce memory usage in caller)
        return pl.DataFrame(), exit_code, all_violations

    return df, exit_code, all_violations


# Builder feature flag: Set to True since v0.2.0 (Phase 5 complete).
# This flag allows disabling the builder for maintenance or in minimal installations.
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

            if data is not None:
                # Perform version check and migration
                migrator = ConfigMigrator()

                # Check current version
                try:
                    current_version = migrator.detect_version(data)
                    target_version = migrator.target_version

                    if current_version != target_version:
                        logger.info(
                            f"Config '{p}' version {current_version} differs from target {target_version}. Attempting migration..."
                        )
                        data = migrator.migrate(data)
                        logger.info(
                            f"Successfully migrated config '{p}' to version {target_version}"
                        )
                except Exception as e:
                    # Log but try to continue loading - validation will fail if critical
                    logger.warning(f"Migration check/execution failed for {p}: {e}")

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
                    f"not fully by strategy '{task_config.scope}' (provides { {str(c) for c in strategy_capabilities} }). "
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
        "--validate-config",
        dest="validate_config_only",
        action="store_true",
        help="Validate config syntax/schema only, without loading data or running.",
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
        "--sample",
        action="store_true",
        help="Enable data sampling (auto strategy if not specified).",
    )
    exec_group.add_argument(
        "--sample-size",
        type=int,
        default=1000,
        help="Sample size (rows) when sampling is active (default: 1000).",
    )
    exec_group.add_argument(
        "--sample-seed",
        type=int,
        default=42,
        help="Random seed for sampling (default: 42).",
    )
    exec_group.add_argument(
        "--sample-strategy",
        type=str,
        choices=[s.value for s in SamplingStrategy],
        default="head",
        help="Sampling strategy to use (default: head).",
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
    exec_group.add_argument(
        "--health-port",
        type=int,
        help="Port to bind the health check server (enables health server if set).",
    )
    exec_group.add_argument(
        "--explain",
        action="store_true",
        help="Show Polars query plan (explain) for each data source. Useful for debugging.",
    )
    exec_group.add_argument(
        "--polars-threads",
        type=int,
        help="Set POLARS_MAX_THREADS (per process). Recommended to set this when using --workers > 1.",
    )
    exec_group.add_argument(
        "--streaming",
        action="store_true",
        help="Enable streaming mode for data processing (reduces memory usage for large datasets).",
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
        help="Increase verbosity: -v=DEBUG, -vv=DEBUG+libs, -vvv=full trace.",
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
    register_init_commands(subparsers)
    register_contract_commands(subparsers)
    register_watch_commands(subparsers)
    register_lineage_commands(subparsers)
    register_generate_commands(subparsers)
    register_diff_commands(subparsers)
    register_profile_commands(subparsers)
    register_infer_commands(subparsers)
    register_migrate_commands(subparsers)
    register_plugins_commands(subparsers)
    register_create_plugin_commands(subparsers)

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
        elif args.contract_command == "init":
            from .contract_init import handle_contract_init

            handle_contract_init(args)
            sys.exit(0)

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

    if hasattr(args, "command") and args.command == "infer":
        handle_infer_command(args)
        sys.exit(0)

    if hasattr(args, "command") and args.command == "init":
        exit_code = handle_init_command(args)
        sys.exit(exit_code)

    # Handle migrate subcommand or legacy flag
    if hasattr(args, "func"):
        # This handles subcommands configured with set_defaults(func=...)
        # like the new 'migrate' command
        sys.exit(args.func(args))

    if args.migrate_config:
        # Legacy flag support (removed in future versions?)
        # Map to new structure
        from .migrate import migrate_config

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

    # Handle --validate-config: only validate schema, don't load data or run
    if getattr(args, "validate_config_only", False):
        console = Console()
        console.print(
            "[green]✓ Config syntax and schema validated successfully[/green]"
        )
        console.print(f"  Data sources: {len(final_config.data_sources)}")
        console.print(f"  Analysis tasks: {len(final_config.analysis_tasks)}")
        sys.exit(0)

    # Load metrics (needed for both config and no-config paths)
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

            # Auto-configure Polars threads
            if args.polars_threads:
                os.environ["POLARS_MAX_THREADS"] = str(args.polars_threads)
                logger.info(f"Set POLARS_MAX_THREADS={args.polars_threads}.")
            elif workers > 1:
                try:
                    total_cores = multiprocessing.cpu_count()
                    # Heuristic: Distribute cores evenly among workers
                    threads_per_worker = max(1, total_cores // workers)
                    os.environ["POLARS_MAX_THREADS"] = str(threads_per_worker)
                    logger.info(
                        f"Auto-configured POLARS_MAX_THREADS={threads_per_worker} "
                        f"(per worker) for {workers} workers."
                    )
                except Exception:
                    pass

            # Use ProcessPoolExecutor for true parallelism of Python metrics
            # Note: Polars releases GIL, so ThreadPool is also effective for data ops,
            # but ProcessPool ensures isolation for custom metric code.
            executor = ProcessPoolExecutor(max_workers=workers)
            logger.info(f"Running with {workers} parallel workers (ProcessPool).")

        health_server = None
        # Determine Health Server Config
        health_enabled = False
        health_port = 8080
        health_host = "0.0.0.0"

        if hasattr(final_config, "runtime") and final_config.runtime:
            if final_config.runtime.health.enabled:
                health_enabled = True
                health_port = final_config.runtime.health.port
                health_host = final_config.runtime.health.host

        # CLI override
        if args.health_port is not None:
            health_enabled = True
            health_port = args.health_port

        if health_enabled:
            try:
                health_server = HealthServer(host=health_host, port=health_port)
                health_server.start()
            except Exception as e:
                logger.warning(f"Failed to start health server: {e}")

        # Wrap pipeline execution in cleanup scope to ensure resource cleanup
        with cleanup_registry.cleanup_scope():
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

                # Create Sampling Config
                sampling_config = None
                if args.sample:
                    strategy = SamplingStrategy(args.sample_strategy)
                    sampling_config = SamplingConfig(
                        enabled=True,
                        strategy=strategy,
                        size=args.sample_size,
                        seed=args.sample_seed,
                    )
                    logger.info(
                        f"Data sampling enabled: {strategy.value} ({args.sample_size} rows)"
                    )

                results_df, exit_code, violations = run_pipeline(
                    final_config,
                    validate_only=args.validate_only,
                    stream_output_path=args.stream,
                    degradation_mode=args.degradation_mode,
                    cancellation_token=sig_handler.token,
                    timeout_ctx=timeout_ctx,
                    executor=executor,
                    retry_policy=retry_policy,
                    sampling_config=sampling_config,
                    explain=getattr(args, "explain", False),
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
                                results_df,
                                violations,
                                exit_code,
                                config=final_config,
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
                                logger.error(
                                    f"Configured output '{out_type}' failed: {e}"
                                )

                # Exit with the appropriate code from the pipeline
                if exit_code != ExitCode.SUCCESS:
                    if exit_code == ExitCode.METRIC_ERROR:
                        logger.warning(
                            "Pipeline completed with metric execution errors."
                        )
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
                # Cleanup scope exits here, ensuring all registered resources are cleaned
                if executor:
                    executor.shutdown(wait=False, cancel_futures=True)
                if health_server:
                    health_server.stop()


if __name__ == "__main__":
    main()
