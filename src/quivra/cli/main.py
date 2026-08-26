# src/quivra/cli/main.py
"""
Main entry point for the Quivra CLI.

This module handles command-line argument parsing and dispatches commands
to their respective handlers (validate, infer, run, etc.).
"""

import cProfile
import multiprocessing
import os
import pstats
import sys
import time
from argparse import Namespace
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
    OperationCancelledError,
    PluginError,
    QuivraError,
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
from .errors import format_config_error, print_error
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


#: QuivraError subclasses that have a dedicated exit code, most specific
#: first - `isinstance` matching walks this in order.
_ERROR_EXIT_CODES: tuple[tuple[type[QuivraError], int], ...] = (
    (OperationCancelledError, ExitCode.CANCELLED),
    (TimeoutExpiredError, ExitCode.TIMEOUT_ERROR),
    (PluginError, ExitCode.PLUGIN_ERROR),
    (DataIngestError, ExitCode.DATA_ERROR),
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


def _exit_code_for(error: QuivraError) -> int:
    """Pick the exit code that describes what actually went wrong.

    This handler used to `sys.exit(ExitCode.CONFIG_ERROR)` for every
    QuivraError, so a cancelled run, an expired timeout, a plugin failure and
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


def main() -> None:
    parser = create_parser()
    args = parser.parse_args()

    # Handle completion commands first (--install-completion, --show-completion)
    completion_exit_code = handle_completion_commands(args)
    if completion_exit_code is not None:
        sys.exit(completion_exit_code)

    # Fail closed. `parse_args` always sets this (BooleanOptionalAction,
    # default=True) so the fallback is unreachable today, but a False
    # default means any future caller building a Namespace by hand gets
    # unredacted logs by omission.
    redact = getattr(args, "redact_secrets", True)

    configure_logging(
        verbosity=args.verbose,
        quiet=args.quiet,
        level_name=args.log_level,
        redact_secrets=redact,
        log_format=args.log_format or "text",
    )

    # Configure Schema Cache if path provided
    if getattr(args, "schema_cache_path", None):
        from ..schema_cache import SCHEMA_CACHE

        SCHEMA_CACHE.cache_dir = args.schema_cache_path
        # Ensure it exists
        SCHEMA_CACHE.cache_dir.mkdir(parents=True, exist_ok=True)
        logger.debug(f"Set schema cache path to: {args.schema_cache_path}")

    if getattr(args, "profile_execution", False):
        import atexit

        logger.info("Enable execution profiling (cProfile)...")
        profiler = cProfile.Profile()
        profiler.enable()

        def dump_profile_stats() -> None:
            profiler.disable()
            timestamp = int(time.time())
            prof_file = f"quivra_profile_{timestamp}.prof"
            try:
                stats = pstats.Stats(profiler)
                stats.dump_stats(prof_file)
                # Use stderr to avoid polluting stdout (e.g. if piping json/yaml)
                msg = f"\n[Profile data saved to: {prof_file}]\nAnalyze with: snakeviz {prof_file}"
                print(msg, file=sys.stderr)
            except Exception as e:
                print(f"Failed to save profile data: {e}", file=sys.stderr)

        atexit.register(dump_profile_stats)

    # Handle subcommands
    if hasattr(args, "command") and args.command == "contract":
        if args.contract_command == "lint":
            sys.exit(lint_contract(args.path))
        elif args.contract_command == "verify":
            # `verify` runs a real pipeline, so the metric registry has to be
            # populated first. This branch sits above the discovery call that
            # serves the main run paths, so without this every check failed
            # with "Metric 'column_null_percentage' not found. Available
            # metrics: None registered." - which is to say `contract verify`
            # had never once actually verified anything.
            discover_and_load_all_metrics()
            sys.exit(verify_contract(args.contract_path, args.data_path))
        elif args.contract_command == "init":
            from .contract_init import handle_contract_init

            # Was `handle_contract_init(args); sys.exit(0)` - the result was
            # discarded, so a failure to write the contract exited 0.
            sys.exit(handle_contract_init(args))
        elif args.contract_command == "docs":
            sys.exit(generate_contract_docs(args.contract_path, args.output))

    if hasattr(args, "command") and args.command == "watch":
        from .watch import learn_baselines, run_detection, show_status

        # Was `learn_baselines(args); sys.exit(0)` and the same for status -
        # the last two of the seven dispatch sites that discarded their
        # handler's result.
        if args.watch_command == "learn":
            sys.exit(learn_baselines(args))
        elif args.watch_command == "status":
            sys.exit(show_status(args))
        elif args.watch_command == "run":
            run_detection(args)
            # run_detection exits internally

    if hasattr(args, "command") and args.command == "lineage":
        # Was `handle_lineage_command(args); sys.exit(0)`, discarding the result.
        sys.exit(handle_lineage_command(args))

    if hasattr(args, "command") and args.command == "generate":
        # Was `handle_generate_command(args); sys.exit(0)`, discarding the result.
        sys.exit(handle_generate_command(args))

    if hasattr(args, "command") and args.command == "diff":
        # Was `handle_diff_command(args); sys.exit(0)`, discarding the result.
        sys.exit(handle_diff_command(args))

    if hasattr(args, "command") and args.command == "profile":
        # Was `handle_profile_command(args); sys.exit(0)`, discarding the result.
        sys.exit(handle_profile_command(args))

    if hasattr(args, "command") and args.command == "infer":
        # Was `handle_infer_command(args); sys.exit(0)`, discarding the result.
        sys.exit(handle_infer_command(args))

    if hasattr(args, "command") and args.command == "init":
        exit_code = handle_init_command(args)
        sys.exit(exit_code)

    if hasattr(args, "command") and args.command == "doctor":
        from .doctor import run_doctor

        config_path = None
        if args.config:
            if isinstance(args.config, list):
                # If from root parser (-c ... doctor)
                config_path = str(args.config[0])
            else:
                # If from doctor parser (doctor -c ...)
                config_path = str(args.config)

        # Was `run_doctor(...); sys.exit(0)`, discarding the diagnosis.
        sys.exit(run_doctor(config_path=config_path, quiet=args.quiet))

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

    # Setting the environment variable alone did nothing: `ingest.cache` reads
    # it at import time, which has already happened by the time this runs, and
    # the `@lru_cache` decorators consumed the value there and then. The
    # variable is still set for any subprocess, but the flag is now also
    # applied to this process.
    if args.no_cache:
        os.environ["QUIVRA_FILE_CACHE_SIZE"] = "0"
        from ..ingest.cache import set_caching_disabled

        set_caching_disabled(True)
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

    # Apply logging declared in the loaded config, while preserving explicit
    # CLI verbosity/quiet/level/format choices. Previously RuntimeConfig
    # accepted this whole block and no production path read it.
    config_logging = final_config.runtime.logging
    configured_logging_fields = config_logging.model_fields_set
    if configured_logging_fields:
        cli_controls_level = bool(args.log_level or args.verbose or args.quiet)
        configure_logging(
            verbosity=args.verbose,
            quiet=args.quiet,
            level_name=(
                args.log_level
                if cli_controls_level
                else config_logging.level
                if "level" in configured_logging_fields
                else None
            ),
            redact_secrets=redact,
            log_format=(
                args.log_format
                or (
                    config_logging.format
                    if "format" in configured_logging_fields
                    else "text"
                )
            ),
        )

    # A config that defines no validation tasks checks nothing, and every path
    # below reported success for it:
    #
    #   $ quivra -c empty.yaml                       -> exit 0
    #   $ quivra -c empty.yaml --validate-config
    #     ✓ Config syntax and schema validated successfully
    #       Analysis tasks: 0                        -> exit 0
    #
    # A truncated file, a bad merge, or a `validate:` block lost to a typo'd
    # key all land here, and CI goes green having run nothing. The check is on
    # the *merged* config, so composing `-c sources.yaml -c tasks.yaml` is
    # unaffected. --show-resolved and --list-metrics are deliberately exempt:
    # both are for inspecting a config, including a broken one.
    #
    # There used to be an `if not ... and not ...: pass` here - the test was
    # written and then nothing was done with it.
    if args.config and not (getattr(args, "show_resolved", False) or args.list_metrics):
        if not (final_config.analysis_tasks or final_config.document):
            detail = (
                "it defines data sources but no `validate:` or `document:` tasks"
                if final_config.data_sources
                else "it defines no `validate:` or `document:` tasks"
            )
            print_error(
                format_config_error(
                    message=(
                        f"Nothing to check: {detail}. Running would report "
                        f"success without validating anything."
                    ),
                    config_path=str(args.config[0]),
                    suggestion="Add a `validate:` or `document:` section, or check for a truncated or mis-merged config.",
                )
            )
            sys.exit(ExitCode.CONFIG_ERROR)

    # Handle --validate-config: check everything that can be checked without
    # touching the data. Loading files stays out of scope here - that is what
    # --validate-only and --plan are for.
    #
    # This used to print a green tick and exit 0 having checked nothing beyond
    # the Pydantic parse that already happened during load, so a config naming
    # a metric that does not exist passed. Metric names, metric parameters,
    # unknown dataset references and reference aliases all cost nothing to
    # verify, so they are verified.
    if getattr(args, "validate_config_only", False):
        from ..validation.models import ValidationIssue
        from ..validator import validate_analysis_task

        console = Console()

        # Needed before metric names can be resolved.
        discover_and_load_all_metrics(current_config=final_config)

        issues: list[ValidationIssue] = []
        all_ds_names = [ds.name for ds in final_config.data_sources]
        for task in final_config.analysis_tasks:
            # An empty schema map means "no dataset schemas available", which
            # skips the column-existence checks that would require reading
            # files, while leaving every data-free check in force.
            validate_analysis_task(task, {}, all_ds_names, issues)

        if issues:
            console.print("[red]✗ Config validation failed[/red]")
            for issue in issues:
                console.print(f"  [red]•[/red] {issue.message}")
                if issue.suggestion:
                    console.print(f"    [dim]{issue.suggestion}[/dim]")
            sys.exit(ExitCode.CONFIG_ERROR)

        console.print(
            "[green]✓ Config syntax and schema validated successfully[/green]"
        )
        console.print(f"  Data sources: {len(final_config.data_sources)}")
        console.print(f"  Analysis tasks: {len(final_config.analysis_tasks)}")
        console.print(f"  Document tasks: {len(final_config.document)}")
        console.print(
            "  [dim]Data files were not read; use --validate-only to check them.[/dim]"
        )
        sys.exit(0)

    # Handle --show-resolved: display fully resolved config and exit
    if getattr(args, "show_resolved", False):
        console = Console()
        console.print("[bold cyan]Resolved Configuration:[/bold cyan]\n")

        # Convert RootConfig to dict and print as YAML
        import yaml

        config_dict = final_config.model_dump(
            mode="python", exclude_none=True, exclude_defaults=False
        )
        yaml_output = yaml.dump(config_dict, default_flow_style=False, sort_keys=False)
        # Redacted before printing. This dumped the resolved config verbatim, so
        # `--show-resolved` printed database passwords and Slack webhook tokens
        # in clear:
        #
        #   connection_uri: postgres://u:PWDLEAK123@h/db
        #   webhook_url: https://hooks.slack.com/services/T00/B00/XXXXSECRET
        #
        # while the run log, `--plan` and the history database all masked them.
        # `--redact-secrets` did not help either - the flag never reached this
        # path. Redaction is applied unconditionally here rather than gated on
        # that flag, because a config dump is the one place every credential in
        # the file appears at once.
        # `--redact-secrets` uses `BooleanOptionalAction` with `default=True`,
        # so the dest is `redact_secrets` and `--no-redact-secrets` sets it
        # False. Reading a `no_redact_secrets` attribute instead would always
        # miss and always redact, which is safe but would silently ignore the
        # documented opt-out.
        if getattr(args, "redact_secrets", True):
            yaml_output = redact_text(yaml_output)
        console.print(yaml_output)
        sys.exit(0)

    # Load metrics (needed for both config and no-config paths)
    discover_and_load_all_metrics(current_config=final_config)
    if args.list_metrics:
        print_available_metrics()
        sys.exit(0)

    if args.validate_only or args.plan:
        if not (
            final_config.data_sources
            or final_config.analysis_tasks
            or final_config.document
        ):
            pass

        dry_run_level = DryRunLevel.PLAN if args.plan else DryRunLevel.PLAN
        # Defaulting both to PLAN level for now to ensure metrics are checked,
        # as validate_config used to check metrics too.

        dry_run_executor = DryRunExecutor(
            final_config, DryRunConfig(level=dry_run_level)
        )
        plan = dry_run_executor.create_plan()

        # The default output format is ``table``. Restricting this to
        # ``markdown`` made the documented ``quivra -c config.yaml --plan``
        # command exit successfully without printing the plan. Structured
        # formats are handled by the formatter block below; both human-facing
        # formats use the Rich plan renderer.
        if args.plan and args.format in ("table", "markdown"):
            print_execution_plan(plan)

        # Create a diagnostic report for formatters/exit code.
        from ..validation.models import ConfigValidationReport, ValidationSummary

        status = "passed" if plan.valid else "failed"
        result = ConfigValidationReport(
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
            plan_formatter: ValidationFormatter
            if args.format == "json":
                plan_formatter = JsonFormatter()
            elif args.format == "yaml":
                plan_formatter = YamlFormatter()
            elif args.format == "junit":
                plan_formatter = JunitFormatter()

            if args.out:
                with open(args.out, "w") as f:
                    plan_formatter.write(result, f)
            else:
                plan_formatter.write(result, sys.stdout)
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
    token = CancellationToken()
    with SignalHandler(token) as sig_handler, ExitStack() as _timeout_stack:
        timeout_ctx = None
        if args.timeout:
            # Entered, not merely constructed. `TimeoutContext.__enter__` is
            # what sets `_deadline`; without it `is_expired` reads
            # `_deadline is None` and returns False forever, so `check()` never
            # raises and `--timeout` did nothing at all.
            #
            # Measured before the fix: a twelve-task run taking 22.9s exited 0
            # under `--timeout 1`, with no timeout mentioned anywhere in the
            # output. The evaluator was calling `timeout_ctx.check()` at three
            # points the whole time; the context it was checking had no
            # deadline.
            #
            # `timeout/__init__.py`'s own docstring shows the intended shape,
            # `with timeout_ctx or NullTimeoutContext():` - this is that, held
            # open for the length of the run.
            timeout_ctx = _timeout_stack.enter_context(
                TimeoutContext(seconds=args.timeout)
            )

        pool_executor: Executor | None = None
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
            pool_executor = ProcessPoolExecutor(
                max_workers=workers,
                mp_context=multiprocessing.get_context("spawn"),
                initializer=_initialize_parallel_worker,
                initargs=(final_config,),
            )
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

                progress = None
                progress_callback = None
                if getattr(args, "progress", False) and not args.quiet:
                    progress = Progress(console=Console(stderr=True))
                    progress.start()
                    progress_callback = RichProgressAdapter(
                        progress, "Evaluating slices"
                    ).callback

                try:
                    # Configured outputs are always resolved as part of the
                    # semantic preflight. Validation-only and stream-only runs
                    # do not execute them, preserving their documented mode.
                    configured_actions = configured_output_actions(final_config.outputs)
                    run_actions: tuple[ResultAction, ...]
                    if args.validate_only or args.stream:
                        run_actions = ()
                    else:
                        run_actions = (
                            _build_cli_output_action(args),
                            *configured_actions,
                        )

                    pipeline_result = run_pipeline(
                        final_config,
                        validate_only=args.validate_only,
                        stream_output_path=args.stream,
                        degradation_mode=args.degradation_mode,
                        cancellation_token=sig_handler.token,
                        timeout_ctx=timeout_ctx,
                        executor=pool_executor,
                        retry_policy=retry_policy,
                        sampling_config=sampling_config,
                        explain=getattr(args, "explain", False),
                        explain_optimized=getattr(args, "explain_optimized", False),
                        streaming=getattr(args, "streaming", False),
                        profile_timing=getattr(args, "profile_timing", False),
                        batch_metrics=not getattr(args, "no_batch_metrics", False),
                        store_results=getattr(args, "store_results", False),
                        db_path=getattr(args, "db_path", ".quivra/history.db"),
                        compare_to_baseline=getattr(args, "compare_to_baseline", False),
                        baseline_runs=getattr(args, "baseline_runs", 5),
                        baseline_tolerance=getattr(args, "baseline_tolerance", None),
                        on_progress=progress_callback,
                        result_actions=run_actions,
                    )
                    if isinstance(pipeline_result, ValidationResult):
                        result_obj = pipeline_result
                        results_df, exit_code, violations = result_obj
                    else:
                        # Test doubles and older embedded runners may still
                        # return the pre-v2 tuple.
                        results_df, exit_code, violations = pipeline_result
                        result_obj = ValidationResult.from_pipeline(
                            results_df,
                            exit_code,
                            violations,
                            config=final_config,
                        )
                        execute_result_actions(result_obj, run_actions)
                        exit_code = ExitCode(result_obj.exit_code)
                finally:
                    if progress is not None:
                        progress.stop()
                if args.validate_only:
                    if exit_code == ExitCode.SUCCESS:
                        logger.info("Pipeline validation successful.")
                        sys.exit(ExitCode.SUCCESS)
                    else:
                        sys.exit(exit_code)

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

                # Exit with the appropriate code from the pipeline
                exit_code = ExitCode(result_obj.exit_code)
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
                _warn_about_stale_outputs(final_config)
                error = format_config_error(
                    message=str(e),
                    suggestion="Check your configuration file",
                )
                print_error(error)
                sys.exit(_exit_code_for(e))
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
                if pool_executor:
                    pool_executor.shutdown(wait=False, cancel_futures=True)
                if health_server:
                    health_server.stop()


if __name__ == "__main__":
    main()
