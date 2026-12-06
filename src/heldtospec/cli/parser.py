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


def _add_io_arguments(group: argparse._ArgumentGroup) -> None:
    group.add_argument("-c", "--config", action="append", type=Path, help=HELP_CONFIG)
    group.add_argument("--out", type=Path, help=HELP_OUT)
    group.add_argument("--stream", type=Path, help="Stream results to Parquet file.")
    group.add_argument(
        "--format",
        choices=["table", "markdown", "json", "csv", "parquet", "yaml", "junit"],
        default="table",
        help=HELP_FORMAT,
    )
    group.add_argument(
        "--validate",
        "--dry-run",
        dest="validate_only",
        action="store_true",
        help=HELP_VALIDATE,
    )
    group.add_argument(
        "--validate-config",
        dest="validate_config_only",
        action="store_true",
        help="Validate config syntax/schema only, without loading data or running.",
    )
    group.add_argument(
        "--show-resolved",
        action="store_true",
        help="Display the fully resolved config (after inheritance and includes) and exit.",
    )
    group.add_argument(
        "--plan",
        action="store_true",
        help="Generate an execution plan without running analysis.",
    )
    group.add_argument("--no-cache", action="store_true", help=HELP_NO_CACHE)
    group.add_argument(
        "--timeout",
        type=float,
        help="Global timeout for the pipeline execution in seconds.",
    )
    group.add_argument(
        "--profile-execution",
        action="store_true",
        help="Enable Python cProfile for performance debugging.",
    )
    group.add_argument(
        "--schema-cache-path",
        type=Path,
        help="Path to directory for caching inferred schemas.",
    )


def _add_sampling_arguments(group: argparse._ArgumentGroup) -> None:
    group.add_argument(
        "--sample",
        action="store_true",
        help="Enable data sampling (auto strategy if not specified).",
    )
    group.add_argument(
        "--sample-size",
        type=int,
        default=1000,
        help="Sample size (rows) when sampling is active (default: 1000).",
    )
    group.add_argument(
        "--sample-seed",
        type=int,
        default=42,
        help="Random seed for sampling (default: 42).",
    )
    group.add_argument(
        "--sample-strategy",
        type=str,
        choices=[strategy.value for strategy in SamplingStrategy],
        default="head",
        help="Sampling strategy to use (default: head).",
    )
    group.add_argument(
        "--stratify-col",
        type=str,
        default=None,
        metavar="COLUMN",
        help="Column to stratify by. Required by --sample-strategy stratified, "
        "which cannot run without it.",
    )


def _add_resilience_arguments(group: argparse._ArgumentGroup) -> None:
    group.add_argument(
        "--parallel",
        action="store_true",
        help="Enable parallel execution (auto-detects CPU count if --workers not specified).",
    )
    group.add_argument(
        "-j",
        "--workers",
        type=int,
        default=1,
        help="Number of parallel workers for ingestion and evaluation (default: 1).",
    )
    group.add_argument(
        "--degradation-mode",
        choices=["strict", "allow_partial"],
        default=None,
        help=(
            "Degradation mode: 'strict' (fail fast) or 'allow_partial' (continue "
            "on error). Overrides the config's degradation.continue_on_error; "
            "defaults to strict unless the config opts into partial runs."
        ),
    )
    group.add_argument(
        "--retry-attempts",
        type=int,
        default=None,
        help=(
            "Enable retries for remote sources, with this many attempts. "
            "Retries are OFF unless this or --retry-delay is given; passing "
            "only --retry-delay uses 3 attempts."
        ),
    )
    group.add_argument(
        "--retry-delay",
        type=float,
        default=None,
        help=(
            "Enable retries for remote sources, with this initial delay in "
            "seconds. Retries are OFF unless this or --retry-attempts is "
            "given; passing only --retry-attempts uses 1.0s."
        ),
    )
    group.add_argument(
        "--health-port",
        type=int,
        help="Port to bind the health check server (enables health server if set).",
    )


def _add_engine_arguments(group: argparse._ArgumentGroup) -> None:
    group.add_argument(
        "--explain",
        action="store_true",
        help="Show Polars logical query plan (explain) for each data source.",
    )
    group.add_argument(
        "--explain-optimized",
        action="store_true",
        help="Show Polars optimized query plan for each data source.",
    )
    group.add_argument(
        "--polars-threads",
        type=int,
        help="Set POLARS_MAX_THREADS (per process). Recommended with --workers > 1.",
    )
    group.add_argument(
        "--streaming",
        action="store_true",
        help="Enable streaming mode for data processing (reduces memory usage).",
    )
    group.add_argument(
        "--profile-timing",
        action="store_true",
        help="Output detailed timing information per task and data source.",
    )
    group.add_argument(
        "--progress",
        action="store_true",
        help="Display slice-evaluation progress on stderr (disabled by --quiet).",
    )
    group.add_argument(
        "--no-batch-metrics",
        action="store_true",
        help="Disable metric computation batching (vertical fusion) optimization.",
    )


def _add_logging_arguments(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("Logging")
    group.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase verbosity: -v=DEBUG, -vv=DEBUG+libs, -vvv=full trace.",
    )
    group.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress output unless an error occurs.",
    )
    group.add_argument(
        "--log-level",
        help="Explicit log level (DEBUG, INFO, WARNING, ERROR, CRITICAL).",
    )
    group.add_argument(
        "--log-format",
        choices=[log_format.value for log_format in LogFormat],
        default=None,
        help="Log output format (text=rich console, json=structured data).",
    )
    redact_action = group.add_argument(
        "--redact-secrets",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "Redact potential secrets in logs (enabled by default; "
            "use --no-redact-secrets only in a controlled environment)."
        ),
    )

    # Python 3.10 appends another default to BooleanOptionalAction help.
    if redact_action.help:
        redact_action.help = redact_action.help.removesuffix(" (default: %(default)s)")


def _add_utility_arguments(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("Utility")
    group.add_argument("--list-metrics", action="store_true", help=HELP_LIST_METRICS)
    group.add_argument(
        "--build-config",
        type=Path,
        nargs="?",
        const=True,
        help=HELP_BUILD_CONFIG,
    )
    group.add_argument(
        "--migrate-config",
        type=Path,
        help="Migrate a configuration file to the latest version.",
    )
    group.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    group.add_argument(
        "--install-completion",
        action="store_true",
        help="Install shell completion for the current shell",
    )
    group.add_argument(
        "--show-completion",
        action="store_true",
        help="Show shell completion script",
    )
    group.add_argument(
        "--completion-shell",
        choices=["bash", "zsh", "fish"],
        help="Specify shell for completion (auto-detected if not provided)",
    )


def _add_history_arguments(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("History & Trends")
    group.add_argument(
        "--store-results",
        action="store_true",
        help="Store execution results in the local history database.",
    )
    group.add_argument(
        "--db-path",
        type=str,
        default=".heldtospec/history.db",
        help="Path to the history SQLite database.",
    )
    group.add_argument(
        "--compare-to-baseline",
        action="store_true",
        help=(
            "Report each metric against its historical baseline (avg of the "
            "last N runs). Use --baseline-tolerance to make a deviation fail "
            "the run."
        ),
    )
    group.add_argument(
        "--baseline-runs",
        type=int,
        default=5,
        help="Number of previous runs to use for baseline calculation.",
    )
    group.add_argument(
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


def _add_subcommands(parser: argparse.ArgumentParser) -> None:
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    for register_commands in (
        register_init_commands,
        register_contract_commands,
        register_watch_commands,
        register_lineage_commands,
        register_generate_commands,
        register_diff_commands,
        register_profile_commands,
        register_infer_commands,
        register_migrate_commands,
        register_plugins_commands,
        register_create_plugin_commands,
        register_export_dbt_commands,
        register_doctor_commands,
    ):
        register_commands(subparsers)


def create_parser() -> argparse.ArgumentParser:
    """Create and configure the argument parser."""
    parser = argparse.ArgumentParser(
        prog="heldtospec",
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    execution = parser.add_argument_group("Execution")
    _add_io_arguments(execution)
    _add_sampling_arguments(execution)
    _add_resilience_arguments(execution)
    _add_engine_arguments(execution)
    _add_logging_arguments(parser)
    _add_utility_arguments(parser)
    _add_history_arguments(parser)
    _add_subcommands(parser)
    return parser
