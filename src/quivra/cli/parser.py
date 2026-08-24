import argparse
from pathlib import Path

from .. import __version__
from ..observability.types import LogFormat
from ..sampling import SamplingStrategy
from .contract import register_contract_commands
from .create_plugin import register_create_plugin_commands
from .dbt import register_export_dbt_commands
from .diff import register_diff_commands
from .doctor import register_doctor_commands
from .generate import register_generate_commands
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
from .infer import register_infer_commands
from .init import register_init_commands
from .lineage import register_lineage_commands
from .migrate import register_migrate_commands
from .plugins import register_plugins_commands
from .profile import register_profile_commands
from .watch import register_watch_commands


def create_parser() -> argparse.ArgumentParser:
    """Create and configure the argument parser."""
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
        # `table` was in OutputFormat but never offered here, and `markdown`
        # rendered a Rich table rather than markdown. The default keeps the
        # rich console view users already saw - only its name changes - while
        # `--format markdown` now actually produces markdown.
        choices=["table", "markdown", "json", "csv", "parquet", "yaml", "junit"],
        default="table",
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
        "--show-resolved",
        action="store_true",
        help="Display the fully resolved config (after inheritance and includes) and exit.",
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
        "--profile-execution",
        action="store_true",
        help="Enable Python cProfile for performance debugging.",
    )
    exec_group.add_argument(
        "--schema-cache-path",
        type=Path,
        help="Path to directory for caching inferred schemas.",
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
        # Default None so the config's `degradation.continue_on_error` decides.
        # A hardcoded "allow_partial" here overrode the config entirely, which is
        # why a completely missing data file still exited 0.
        default=None,
        help=(
            "Degradation mode: 'strict' (fail fast) or 'allow_partial' (continue "
            "on error). Overrides the config's degradation.continue_on_error; "
            "defaults to strict unless the config opts into partial runs."
        ),
    )
    exec_group.add_argument(
        "--retry-attempts",
        type=int,
        default=None,
        help=(
            "Enable retries for remote sources, with this many attempts. "
            "Retries are OFF unless this or --retry-delay is given; passing "
            "only --retry-delay uses 3 attempts."
        ),
    )
    exec_group.add_argument(
        "--retry-delay",
        type=float,
        default=None,
        help=(
            "Enable retries for remote sources, with this initial delay in "
            "seconds. Retries are OFF unless this or --retry-attempts is "
            "given; passing only --retry-attempts uses 1.0s."
        ),
    )
    exec_group.add_argument(
        "--health-port",
        type=int,
        help="Port to bind the health check server (enables health server if set).",
    )
    exec_group.add_argument(
        "--explain",
        action="store_true",
        help="Show Polars logical query plan (explain) for each data source.",
    )
    exec_group.add_argument(
        "--explain-optimized",
        action="store_true",
        help="Show Polars optimized query plan for each data source.",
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
    exec_group.add_argument(
        "--profile-timing",
        action="store_true",
        help="Output detailed timing information per task and data source.",
    )
    exec_group.add_argument(
        "--progress",
        action="store_true",
        help="Display slice-evaluation progress on stderr (disabled by --quiet).",
    )
    exec_group.add_argument(
        "--no-batch-metrics",
        action="store_true",
        help="Disable metric computation batching (vertical fusion) optimization.",
    )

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
        help="Suppress output unless an error occurs.",
    )
    logger_group.add_argument(
        "--log-level",
        help="Explicit log level (DEBUG, INFO, WARNING, ERROR, CRITICAL).",
    )
    logger_group.add_argument(
        "--log-format",
        choices=[f.value for f in LogFormat],
        default=None,
        help="Log output format (text=rich console, json=structured data).",
    )
    logger_group.add_argument(
        "--redact-secrets",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "Redact potential secrets in logs (enabled by default; "
            "use --no-redact-secrets only in a controlled environment)."
        ),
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
    # Read the real package version rather than hardcoding it - a literal here
    # silently drifted to 0.2.0 while the package shipped 0.3.0.
    util_group.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )

    # Shell Completion
    util_group.add_argument(
        "--install-completion",
        action="store_true",
        help="Install shell completion for the current shell",
    )
    util_group.add_argument(
        "--show-completion",
        action="store_true",
        help="Show shell completion script",
    )
    util_group.add_argument(
        "--completion-shell",
        choices=["bash", "zsh", "fish"],
        help="Specify shell for completion (auto-detected if not provided)",
    )

    # History & Trends
    history_group = parser.add_argument_group("History & Trends")
    history_group.add_argument(
        "--store-results",
        action="store_true",
        help="Store execution results in the local history database.",
    )
    history_group.add_argument(
        "--db-path",
        type=str,
        default=".quivra/history.db",
        help="Path to the history SQLite database.",
    )
    history_group.add_argument(
        "--compare-to-baseline",
        action="store_true",
        # Said "Enforce checks against historical baseline". It enforced
        # nothing: the comparison computed a deviation, logged it at INFO, and
        # never touched the exit code or the violation list, so a drifted
        # metric could not fail a build. Reporting is what it does; enforcing
        # is what --baseline-tolerance now adds.
        help=(
            "Report each metric against its historical baseline (avg of the "
            "last N runs). Use --baseline-tolerance to make a deviation fail "
            "the run."
        ),
    )
    history_group.add_argument(
        "--baseline-runs",
        type=int,
        default=5,
        help="Number of previous runs to use for baseline calculation.",
    )
    history_group.add_argument(
        "--baseline-tolerance",
        type=float,
        default=None,
        metavar="PCT",
        help=(
            "Fail the run when a metric deviates from its baseline by more "
            "than this percentage. Off by default, so --compare-to-baseline "
            "alone only reports."
        ),
    )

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
    register_export_dbt_commands(subparsers)
    register_doctor_commands(subparsers)

    return parser
