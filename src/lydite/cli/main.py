# src/lydite/cli/main.py
"""
Main entry point for the Lydite CLI.

This module handles command-line argument parsing and dispatches commands
to their respective handlers (validate, infer, run, etc.).
"""

import cProfile
import multiprocessing
import os
import pstats
import sys
import time
from argparse import ArgumentParser, Namespace
from concurrent.futures import Executor, ProcessPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from typing import cast

from rich.console import Console
from rich.progress import Progress

from ..actions import (
    ResultAction,
    configured_output_actions,
    execute_result_actions,
)
from ..api import ValidationResult
from ..cancellation import CancellationToken
from ..config import RootConfig
from ..dry_run import DryRunConfig, DryRunExecutor, DryRunLevel
from ..errors import (
    ConfigError,
    DataIngestError,
    ExitCode,
    LyditeError,
    OperationCancelledError,
    PluginError,
    TimeoutExpiredError,
)
from ..health import HealthServer
from ..log import logger
from ..metric_loader import discover_and_load_all_metrics
from ..redaction import redact_text
from ..resources import cleanup_registry
from ..retry import RetryPolicy
from ..sampling import SamplingConfig, SamplingStrategy
from ..timeout import TimeoutContext
from ..validation.converter import convert_to_report
from ..validation.formatters import (
    JsonFormatter,
    JunitFormatter,
    ValidationFormatter,
    YamlFormatter,
)
from ..validation.thresholds import ThresholdViolation
from .completion import handle_completion_commands
from .config_loader import load_configs_from_paths
from .contract import generate_contract_docs, lint_contract, verify_contract
from .diff import handle_diff_command
from .errors import (
    LyditeUserError,
    format_config_error,
    presentation_for,
    print_error,
)
from .generate import handle_generate_command
from .infer import handle_infer_command
from .init import handle_init_command
from .introspection import (
    print_available_metrics,
    print_execution_plan,
)
from .lineage import handle_lineage_command
from .log import configure_logging
from .output import OutputFormat, output_results
from .parser import create_parser
from .profile import handle_profile_command
from .progress_adapter import RichProgressAdapter
from .runner import run_pipeline
from .signals import SignalHandler

# Builder feature flag: Set to True since v0.2.0 (Phase 5 complete).
# This flag allows disabling the builder for maintenance or in minimal installations.
BUILDER_AVAILABLE = True


#: LyditeError subclasses that have a dedicated exit code, most specific
#: first - `isinstance` matching walks this in order.
_ERROR_EXIT_CODES: tuple[tuple[type[LyditeError], int], ...] = (
    (OperationCancelledError, ExitCode.CANCELLED),
    (TimeoutExpiredError, ExitCode.TIMEOUT_ERROR),
    (PluginError, ExitCode.PLUGIN_ERROR),
    (DataIngestError, ExitCode.DATA_ERROR),
)

# Subcommands handled directly in this module. Commands configured with an
# argparse ``func`` default are intentionally absent and validated separately.
_DISPATCHED_SUBCOMMANDS = frozenset(
    {
        "contract",
        "watch",
        "lineage",
        "generate",
        "diff",
        "profile",
        "infer",
        "init",
        "doctor",
    }
)


def _warn_about_stale_outputs(config: RootConfig) -> None:
    """Say which configured output files are now out of date.

    A run that dies before its outputs execute leaves whatever the *previous*
    run wrote in place. Verified: a passing run writes `stale.json` with
    `passed: true`, the next run fails to load its only data source and exits 2,
    and `stale.json` still says `passed: true` with the earlier run's `run_id`.
    The junit report behaves the same way, which is worse - CI publishes that
    file, so the test report shows the previous green suite.

    A warning is a weak fix in general, and findings 443 and 453 are about
    exactly how weak: nobody reads the log of a *passing* build. This case is
    the opposite. The run has already failed loudly with a CRITICAL line and a
    non-zero exit, so whoever is reading anything is reading this. Deleting the
    files instead would destroy an artefact the user may still want, and
    rerouting the failure through the normal result path so outputs run is a
    change to error flow well beyond what this defect justifies.
    """
    paths = []
    for entry in getattr(config, "outputs", None) or []:
        if not isinstance(entry, dict):
            continue
        path = entry.get("path") or entry.get("file_path")
        if path and Path(str(path)).exists():
            paths.append(str(path))
    if paths:
        logger.warning(
            "Outputs were not written because the run failed. These files are "
            "left over from an earlier run and do not describe this one: %s",
            ", ".join(sorted(paths)),
        )


def _exit_code_for(error: LyditeError) -> int:
    """Pick the exit code that describes what actually went wrong.

    This handler used to `sys.exit(ExitCode.CONFIG_ERROR)` for every
    LyditeError, so a cancelled run, an expired timeout, a plugin failure and
    an unreadable file were all reported as "your config is broken".
    ExitCode.TIMEOUT_ERROR, ExitCode.CANCELLED and ExitCode.PLUGIN_ERROR were
    documented in the exit-code table and used nowhere in src/ - a grep for
    each returned zero hits - so no run could ever produce them.

    Anything without a specific mapping keeps the previous CONFIG_ERROR, so
    this only ever narrows a wrong answer into a right one.
    """
    for error_type, code in _ERROR_EXIT_CODES:
        if isinstance(error, error_type):
            return code
    return ExitCode.CONFIG_ERROR


def _initialize_parallel_worker(config: RootConfig) -> None:
    """Populate metric registries in a spawned process-pool worker.

    Forking after Polars has initialized native worker threads can deadlock,
    while spawned processes start with an empty Python metric registry. The
    CLI therefore uses spawn and explicitly reproduces metric discovery,
    including modules named by the resolved configuration, in every worker.
    """
    discover_and_load_all_metrics(current_config=config)


def _build_cli_output_action(args: Namespace) -> ResultAction:
    """Resolve the requested renderer before execution and return its action."""
    format_name = str(args.format)
    output_path = args.out
    formatter: ValidationFormatter | None = None
    output_format: OutputFormat | None = None

    if format_name == "junit":
        formatter = JunitFormatter()
    elif format_name == "yaml":
        formatter = YamlFormatter()
    else:
        try:
            output_format = OutputFormat(format_name)
        except ValueError as error:
            raise ConfigError(f"Unsupported output format: {format_name}") from error
        if output_format == OutputFormat.PARQUET and not output_path:
            raise ConfigError("Parquet output requires --out")

        # Resolve the backing plugin now. ``output_results`` performs the same
        # lookup when it writes, but this check ensures a broken installation
        # fails before any source is loaded or metric is computed.
        if output_format != OutputFormat.MARKDOWN:
            from ..output.registry import output_registry

            plugin_by_format = {
                OutputFormat.TABLE: "stdout",
                OutputFormat.JSON: "json",
                OutputFormat.CSV: "csv",
                OutputFormat.PARQUET: "parquet",
            }
            plugin_name = plugin_by_format[output_format]
            try:
                output_registry.get(plugin_name)
            except KeyError as error:
                raise ConfigError(f"Output plugin '{plugin_name}' not found") from error

    def render(result: ValidationResult) -> None:
        if result.results.is_empty():
            logger.info("Pipeline finished. No results.")
            return
        logger.info("Outputting %d results...", result.results.height)
        if formatter is not None:
            report = convert_to_report(
                result.results,
                cast(list[ThresholdViolation], result._raw_violations),
                ExitCode(
                    int(
                        result.validation_exit_code
                        if result.validation_exit_code is not None
                        else result.exit_code
                    )
                ),
                config=result.config,
            )
            if output_path:
                with Path(output_path).open("w", encoding="utf-8") as stream:
                    formatter.write(report, stream)
            else:
                formatter.write(report, sys.stdout)
            return
        assert output_format is not None
        output_results(
            result,
            output_format,
            output_path,
            record_action=False,
        )

    return ResultAction(
        name=f"output:{format_name}",
        callback=render,
        required=True,
        failure_exit_code=ExitCode.DATA_ERROR,
        details={"path": str(output_path) if output_path else None},
    )


def _configure_cli_environment(args: Namespace) -> bool:
    """Apply process-level logging, cache, and profiler options."""
    redact = getattr(args, "redact_secrets", True)
    configure_logging(
        verbosity=args.verbose,
        quiet=args.quiet,
        level_name=args.log_level,
        redact_secrets=redact,
        log_format=args.log_format or "text",
    )

    if getattr(args, "schema_cache_path", None):
        from ..schema_cache import SCHEMA_CACHE

        SCHEMA_CACHE.cache_dir = args.schema_cache_path
        SCHEMA_CACHE.cache_dir.mkdir(parents=True, exist_ok=True)
        logger.debug("Set schema cache path to: %s", args.schema_cache_path)

    if getattr(args, "profile_execution", False):
        import atexit

        logger.info("Enable execution profiling (cProfile)...")
        profiler = cProfile.Profile()
        profiler.enable()

        def dump_profile_stats() -> None:
            profiler.disable()
            profile_path = f"lydite_profile_{int(time.time())}.prof"
            try:
                pstats.Stats(profiler).dump_stats(profile_path)
                print(
                    f"\n[Profile data saved to: {profile_path}]\n"
                    f"Analyze with: snakeviz {profile_path}",
                    file=sys.stderr,
                )
            except Exception as error:
                print(f"Failed to save profile data: {error}", file=sys.stderr)

        atexit.register(dump_profile_stats)
    return redact


def _dispatch_subcommand(args: Namespace) -> None:
    """Dispatch a parsed subcommand, exiting when one was selected."""
    command = getattr(args, "command", None)
    if command == "contract":
        if args.contract_command == "lint":
            sys.exit(lint_contract(args.path))
        if args.contract_command == "verify":
            discover_and_load_all_metrics()
            sys.exit(verify_contract(args.contract_path, args.data_path))
        if args.contract_command == "init":
            from .contract_init import handle_contract_init

            sys.exit(handle_contract_init(args))
        if args.contract_command == "docs":
            sys.exit(generate_contract_docs(args.contract_path, args.output))

    if command == "watch":
        from .watch import learn_baselines, run_detection, show_status

        if args.watch_command == "learn":
            sys.exit(learn_baselines(args))
        if args.watch_command == "status":
            sys.exit(show_status(args))
        if args.watch_command == "run":
            run_detection(args)
            return

    handlers = {
        "lineage": handle_lineage_command,
        "generate": handle_generate_command,
        "diff": handle_diff_command,
        "profile": handle_profile_command,
        "infer": handle_infer_command,
        "init": handle_init_command,
    }
    if command in handlers:
        sys.exit(handlers[command](args))

    if command == "doctor":
        from .doctor import run_doctor

        config_path = None
        if args.config:
            config_path = str(
                args.config[0] if isinstance(args.config, list) else args.config
            )
        sys.exit(run_doctor(config_path=config_path, quiet=args.quiet))

    if hasattr(args, "func"):
        sys.exit(args.func(args))

    if args.migrate_config:
        from .migrate import migrate_config

        sys.exit(migrate_config(args.migrate_config, dry_run=args.validate_only))


def _configure_file_cache(args: Namespace) -> None:
    """Apply ``--no-cache`` to this process as well as child processes."""
    if not args.no_cache:
        return
    os.environ["LYDITE_FILE_CACHE_SIZE"] = "0"
    from ..ingest.cache import set_caching_disabled

    set_caching_disabled(True)
    logger.info("File caching disabled (--no-cache)")


def _load_root_config(args: Namespace, parser: ArgumentParser) -> RootConfig:
    """Load and merge CLI configs with user-facing error handling."""
    if not args.config:
        if not (args.list_metrics or args.build_config or args.migrate_config):
            parser.error("-c/--config required for pipeline execution.")
        return RootConfig()

    try:
        return load_configs_from_paths(args.config)
    except LyditeError as error:
        logger.critical("Config Error: %s", error)
        print_error(
            format_config_error(
                message=str(error),
                config_path=str(args.config[0]),
            )
        )
        sys.exit(ExitCode.CONFIG_ERROR)
    except Exception as error:
        logger.critical("Config load error: %s", error, exc_info=True)
        print_error(
            format_config_error(
                message=f"Unexpected error loading configuration: {error}",
                config_path=str(args.config[0]),
                suggestion="Check YAML syntax and file encoding",
            )
        )
        sys.exit(ExitCode.CONFIG_ERROR)


def _apply_config_logging(args: Namespace, config: RootConfig, *, redact: bool) -> None:
    """Apply config logging unless an explicit CLI setting takes precedence."""
    config_logging = config.runtime.logging
    configured = config_logging.model_fields_set
    if not configured:
        return
    cli_controls_level = bool(args.log_level or args.verbose or args.quiet)
    configure_logging(
        verbosity=args.verbose,
        quiet=args.quiet,
        level_name=(
            args.log_level
            if cli_controls_level
            else config_logging.level
            if "level" in configured
            else None
        ),
        redact_secrets=redact,
        log_format=(
            args.log_format
            or (config_logging.format if "format" in configured else "text")
        ),
    )


def _reject_empty_validation_config(args: Namespace, config: RootConfig) -> None:
    """Prevent a normal run from reporting success after checking nothing."""
    if not args.config or getattr(args, "show_resolved", False) or args.list_metrics:
        return
    if config.analysis_tasks or config.document:
        return
    detail = (
        "it defines data sources but no `validate:` or `document:` tasks"
        if config.data_sources
        else "it defines no `validate:` or `document:` tasks"
    )
    print_error(
        format_config_error(
            message=(
                f"Nothing to check: {detail}. Running would report success "
                "without validating anything."
            ),
            config_path=str(args.config[0]),
            suggestion=(
                "Add a `validate:` or `document:` section, or check for a "
                "truncated or mis-merged config."
            ),
        )
    )
    sys.exit(ExitCode.CONFIG_ERROR)


def _handle_validate_config_only(args: Namespace, config: RootConfig) -> None:
    """Validate every rule that does not require reading source data."""
    if not getattr(args, "validate_config_only", False):
        return
    from ..validator import collect_config_issues

    console = Console()
    discover_and_load_all_metrics(current_config=config)
    # Shared with `lydite doctor -c`, which used to answer this question with
    # only the schema check that loading performs.
    issues = collect_config_issues(config)

    if issues:
        console.print("[red]✗ Config validation failed[/red]")
        for issue in issues:
            console.print(f"  [red]•[/red] {issue.message}")
            if issue.suggestion:
                console.print(f"    [dim]{issue.suggestion}[/dim]")
        sys.exit(ExitCode.CONFIG_ERROR)

    console.print("[green]✓ Config syntax and schema validated successfully[/green]")
    console.print(f"  Data sources: {len(config.data_sources)}")
    console.print(f"  Analysis tasks: {len(config.analysis_tasks)}")
    console.print(f"  Document tasks: {len(config.document)}")
    console.print(
        "  [dim]Data files were not read; use --validate to check them.[/dim]"
    )
    sys.exit(0)


def _handle_show_resolved(args: Namespace, config: RootConfig) -> None:
    """Render the resolved config, redacting credentials by default."""
    if not getattr(args, "show_resolved", False):
        return
    import yaml

    console = Console()
    console.print("[bold cyan]Resolved Configuration:[/bold cyan]\n")
    config_dict = config.model_dump(
        mode="python", exclude_none=True, exclude_defaults=False
    )
    yaml_output = yaml.dump(config_dict, default_flow_style=False, sort_keys=False)
    if getattr(args, "redact_secrets", True):
        yaml_output = redact_text(yaml_output)
    console.print(yaml_output)
    sys.exit(0)


def _handle_dry_run(args: Namespace, config: RootConfig) -> None:
    """Build and render a semantic execution plan without executing metrics."""
    if not (args.validate_only or args.plan):
        return
    from ..validation.models import ConfigValidationReport, ValidationSummary

    plan = DryRunExecutor(
        config,
        DryRunConfig(level=DryRunLevel.PLAN),
    ).create_plan()
    if args.plan and args.format in ("table", "markdown"):
        print_execution_plan(plan)

    result = ConfigValidationReport(
        summary=ValidationSummary(
            status="passed" if plan.valid else "failed",
            total_metrics=plan.metric_count,
            passed=plan.metric_count if plan.valid else 0,
            failed=len(plan.issues),
            skipped=0,
            error=0,
            duration_seconds=0.0,
        ),
        errors=plan.issues,
    )
    formatter_by_name: dict[str, ValidationFormatter] = {
        "json": JsonFormatter(),
        "yaml": YamlFormatter(),
        "junit": JunitFormatter(),
    }
    if formatter := formatter_by_name.get(args.format):
        if args.out:
            with Path(args.out).open("w", encoding="utf-8") as stream:
                formatter.write(result, stream)
        else:
            formatter.write(result, sys.stdout)
    elif args.format == "markdown" and plan.issues:
        console = Console()
        console.print("\n[bold red]Validation Issues:[/bold red]")
        for issue in plan.issues:
            console.print(f" - [{issue.severity.upper()}] {issue.message}")
            if issue.suggestion:
                console.print(f"   Suggestion: {issue.suggestion}", style="italic dim")
    sys.exit(0 if plan.valid else 1)


def _handle_builder(args: Namespace) -> None:
    """Run the interactive builder when requested."""
    if not args.build_config:
        return
    if not BUILDER_AVAILABLE:
        logger.error("Builder is not yet available. Planned for v1.0 (Phase 5).")
        print("\nERROR: Interactive builder is not yet implemented.", file=sys.stderr)
        print(
            "It will be available in v1.0. For now, please write YAML configs manually.",
            file=sys.stderr,
        )
        sys.exit(1)

    from ..builder.interactive import run_interactive_builder

    path = args.build_config if isinstance(args.build_config, Path) else None
    run_interactive_builder(path)
    sys.exit(0)


def _handle_pre_execution_actions(args: Namespace, config: RootConfig) -> None:
    """Handle inspection and planning modes that exit before normal execution."""
    _handle_validate_config_only(args, config)
    _handle_show_resolved(args, config)
    discover_and_load_all_metrics(current_config=config)
    if args.list_metrics:
        print_available_metrics()
        sys.exit(0)
    _handle_dry_run(args, config)
    _handle_builder(args)


def _create_parallel_executor(args: Namespace, config: RootConfig) -> Executor | None:
    """Create the requested process pool and balance Polars worker threads."""
    if not (args.parallel or args.workers > 1):
        if args.polars_threads:
            # Polars fixes its thread pool when it is imported, and it has no
            # runtime setter -- `pl.thread_pool_size()` is a getter only. By the
            # time this code runs, `polars` is long since imported, so writing
            # the variable here changes nothing in this process. It works under
            # `--parallel` solely because each worker is *spawned* and imports
            # polars afresh with the new value inherited.
            #
            # Serially there is no such worker, so the flag was accepted, logged
            # nothing, and did nothing at all. Saying so is the honest option:
            # making it work would mean parsing argv before importing polars,
            # which is a restructure of CLI startup, not a fix here.
            logger.warning(
                "--polars-threads %s had no effect: Polars fixes its thread "
                "pool at import, so the setting only reaches the spawned "
                "workers of a parallel run. For a serial run, set "
                "POLARS_MAX_THREADS=%s in the environment before starting "
                "Lydite.",
                args.polars_threads,
                args.polars_threads,
            )
        return None

    workers = args.workers
    if args.parallel and workers == 1:
        try:
            workers = multiprocessing.cpu_count()
        except NotImplementedError:
            workers = 4

    if args.polars_threads:
        os.environ["POLARS_MAX_THREADS"] = str(args.polars_threads)
        logger.info("Set POLARS_MAX_THREADS=%s.", args.polars_threads)
    elif workers > 1 and "POLARS_MAX_THREADS" in os.environ:
        # Deliberately left alone. A value already in the environment is an
        # explicit choice by whoever launched the process -- commonly a
        # container CPU limit -- and the auto-tuning below would silently
        # replace it. `multiprocessing.cpu_count()` reports the *host* CPUs,
        # not a cgroup quota, so overwriting it is how a 2-CPU container ends
        # up asking for a 16-thread pool per worker.
        logger.info(
            "POLARS_MAX_THREADS=%s already set; leaving it alone rather than "
            "auto-tuning for %s workers.",
            os.environ["POLARS_MAX_THREADS"],
            workers,
        )
    elif workers > 1:
        try:
            threads_per_worker = max(1, multiprocessing.cpu_count() // workers)
            os.environ["POLARS_MAX_THREADS"] = str(threads_per_worker)
            logger.info(
                "Auto-configured POLARS_MAX_THREADS=%s (per worker) for %s workers.",
                threads_per_worker,
                workers,
            )
        except Exception as error:
            # Best-effort tuning: a run must not fail because the thread count
            # could not be set. Logged rather than swallowed, so "why is this
            # slower than expected" has an answer.
            logger.debug("Could not set POLARS_MAX_THREADS: %s", error)

    executor = ProcessPoolExecutor(
        max_workers=workers,
        mp_context=multiprocessing.get_context("spawn"),
        initializer=_initialize_parallel_worker,
        initargs=(config,),
    )
    logger.info("Running with %s parallel workers (ProcessPool).", workers)
    return executor


def _start_health_server(args: Namespace, config: RootConfig) -> HealthServer | None:
    """Start the configured health endpoint, treating it as best-effort."""
    health = config.runtime.health
    enabled = health.enabled
    port = health.port
    if args.health_port is not None:
        enabled = True
        port = args.health_port
    if not enabled:
        return None

    try:
        server = HealthServer(host=health.host, port=port)
        server.start()
        return server
    except Exception as error:
        logger.warning("Failed to start health server: %s", error)
        return None


def _retry_policy_from_args(args: Namespace) -> RetryPolicy | None:
    if args.retry_attempts is None and args.retry_delay is None:
        return None
    policy = RetryPolicy(
        max_attempts=args.retry_attempts if args.retry_attempts is not None else 3,
        initial_delay=args.retry_delay if args.retry_delay is not None else 1.0,
    )
    logger.info("Retry policy enabled: %s", policy)
    return policy


def _sampling_config_from_args(args: Namespace) -> SamplingConfig | None:
    if not args.sample:
        return None
    strategy = SamplingStrategy(args.sample_strategy)
    config = SamplingConfig(
        enabled=True,
        strategy=strategy,
        size=args.sample_size,
        seed=args.sample_seed,
        stratify_col=args.stratify_col,
    )
    logger.info("Data sampling enabled: %s (%s rows)", strategy.value, args.sample_size)
    return config


def _result_actions(args: Namespace, config: RootConfig) -> tuple[ResultAction, ...]:
    """Resolve configured effects before execution; disable them for dry modes."""
    configured = configured_output_actions(config.outputs)
    if args.validate_only or args.stream:
        return ()
    return (_build_cli_output_action(args), *configured)


def _invoke_pipeline(
    args: Namespace,
    config: RootConfig,
    token: CancellationToken,
    timeout_ctx: TimeoutContext | None,
    executor: Executor | None,
) -> tuple[ValidationResult, ExitCode]:
    """Invoke the pipeline while owning progress and result normalization."""
    progress = None
    progress_callback = None
    if getattr(args, "progress", False) and not args.quiet:
        progress = Progress(console=Console(stderr=True))
        progress.start()
        progress_callback = RichProgressAdapter(progress, "Evaluating slices").callback

    actions = _result_actions(args, config)
    try:
        pipeline_result = run_pipeline(
            config,
            validate_only=args.validate_only,
            stream_output_path=args.stream,
            degradation_mode=args.degradation_mode,
            cancellation_token=token,
            timeout_ctx=timeout_ctx,
            executor=executor,
            retry_policy=_retry_policy_from_args(args),
            sampling_config=_sampling_config_from_args(args),
            explain=getattr(args, "explain", False),
            explain_optimized=getattr(args, "explain_optimized", False),
            streaming=getattr(args, "streaming", False),
            profile_timing=getattr(args, "profile_timing", False),
            batch_metrics=not getattr(args, "no_batch_metrics", False),
            store_results=getattr(args, "store_results", False),
            db_path=getattr(args, "db_path", ".lydite/history.db"),
            compare_to_baseline=getattr(args, "compare_to_baseline", False),
            baseline_runs=getattr(args, "baseline_runs", 5),
            baseline_tolerance=getattr(args, "baseline_tolerance", None),
            on_progress=progress_callback,
            result_actions=actions,
        )
        if isinstance(pipeline_result, ValidationResult):
            result = pipeline_result
            _, exit_code, _ = result
        else:
            results, exit_code, violations = pipeline_result
            result = ValidationResult.from_pipeline(
                results,
                exit_code,
                violations,
                config=config,
            )
            execute_result_actions(result, actions)
        return result, ExitCode(exit_code)
    finally:
        if progress is not None:
            progress.stop()


def _exit_after_pipeline(
    args: Namespace, result: ValidationResult, exit_code: ExitCode
) -> None:
    """Report the terminal mode-specific message and exit with result truth."""
    if args.validate_only:
        if exit_code == ExitCode.SUCCESS:
            logger.info("Pipeline validation successful.")
        sys.exit(exit_code)

    if args.stream:
        if exit_code == ExitCode.SUCCESS:
            logger.info("Pipeline finished. Results streamed to %s.", args.stream)
        else:
            logger.warning(
                "Pipeline finished with exit code %s. Results streamed to %s.",
                exit_code,
                args.stream,
            )
        sys.exit(exit_code)

    final_exit_code = ExitCode(result.exit_code)
    if final_exit_code == ExitCode.METRIC_ERROR:
        logger.warning("Pipeline completed with metric execution errors.")
    elif final_exit_code == ExitCode.THRESHOLD_VIOLATION:
        logger.warning("Pipeline completed with threshold violations.")
    sys.exit(final_exit_code)


def _run_pipeline_command(args: Namespace, config: RootConfig) -> None:
    """Own runtime resources and translate failures into stable CLI exits."""
    token = CancellationToken()
    with SignalHandler(token) as signal_handler, ExitStack() as timeout_stack:
        timeout_ctx = (
            timeout_stack.enter_context(TimeoutContext(seconds=args.timeout))
            if args.timeout
            else None
        )
        executor = _create_parallel_executor(args, config)
        health_server = _start_health_server(args, config)
        with cleanup_registry.cleanup_scope():
            try:
                logger.info("Starting Lydite pipeline...")
                result, exit_code = _invoke_pipeline(
                    args,
                    config,
                    signal_handler.token,
                    timeout_ctx,
                    executor,
                )
                _exit_after_pipeline(args, result, exit_code)
            except LyditeError as error:
                logger.critical("Lydite Error: %s", error)
                _warn_about_stale_outputs(config)
                title, suggestion = presentation_for(error)
                print_error(
                    LyditeUserError(
                        title=title,
                        message=str(error),
                        suggestion=suggestion,
                    )
                )
                sys.exit(_exit_code_for(error))
            except Exception as error:
                logger.critical("Unexpected critical error: %s", error, exc_info=True)
                print_error(
                    format_config_error(
                        message=f"Unexpected error: {error}",
                        suggestion=(
                            "This may be a bug. Please report it with the log output."
                        ),
                    )
                )
                sys.exit(ExitCode.UNEXPECTED_ERROR)
            finally:
                if executor:
                    executor.shutdown(wait=False, cancel_futures=True)
                if health_server:
                    health_server.stop()


def main() -> None:
    parser = create_parser()
    args = parser.parse_args()

    completion_exit_code = handle_completion_commands(args)
    if completion_exit_code is not None:
        sys.exit(completion_exit_code)

    # Everything below `_run_pipeline_command`'s own handler used to be
    # unprotected. Plugin discovery happens in `_handle_pre_execution_actions`,
    # before it, so a third-party plugin that fails the compatibility check
    # raised PluginCompatibilityError straight out of main(): the user got a
    # raw Python traceback and exit 1, rather than the PLUGIN_ERROR (7) that
    # the exception is already mapped to. `_load_root_config` had its own
    # handler, which is why config faults looked clean and this did not.
    #
    # `sys.exit` raises SystemExit, which derives from BaseException, so the
    # normal exits above and the inner handler's own exits pass through here
    # untouched.
    try:
        redact = _configure_cli_environment(args)
        _dispatch_subcommand(args)
        _configure_file_cache(args)
        final_config = _load_root_config(args, parser)
        _apply_config_logging(args, final_config, redact=redact)
        _reject_empty_validation_config(args, final_config)
        _handle_pre_execution_actions(args, final_config)
        _run_pipeline_command(args, final_config)
    except LyditeError as error:
        logger.critical("Lydite Error: %s", error)
        title, suggestion = presentation_for(error)
        print_error(
            LyditeUserError(
                title=title,
                message=str(error),
                suggestion=suggestion,
            )
        )
        sys.exit(_exit_code_for(error))
    except Exception as error:
        logger.critical("Unexpected critical error: %s", error, exc_info=True)
        print_error(
            format_config_error(
                message=f"Unexpected error: {error}",
                suggestion="This may be a bug. Please report it with the log output.",
            )
        )
        sys.exit(ExitCode.UNEXPECTED_ERROR)


if __name__ == "__main__":
    main()
