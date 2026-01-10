import argparse
from pathlib import Path

from ..sampling import SamplingStrategy
from .contract import register_contract_commands
from .create_plugin import register_create_plugin_commands
from .diff import register_diff_commands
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
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "-c",
        "--config",
        action="append",
        type=Path,
        help=HELP_CONFIG,
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--out",
        type=Path,
        help=HELP_OUT,
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--stream",
        type=Path,
        help="Stream results to Parquet file.",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--format",
        choices=["markdown", "json", "csv", "parquet", "yaml", "junit"],
        default="markdown",
        help=HELP_FORMAT,
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--validate",
        "--dry-run",
        dest="validate_only",
        action="store_true",
        help=HELP_VALIDATE,
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--validate-config",
        dest="validate_config_only",
        action="store_true",
        help="Validate config syntax/schema only, without loading data or running.",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--plan",
        action="store_true",
        help="Generate an execution plan without running analysis.",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--no-cache",
        action="store_true",
        help=HELP_NO_CACHE,
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--timeout",
        type=float,
        help="Global timeout for the pipeline execution in seconds.",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--sample",
        action="store_true",
        help="Enable data sampling (auto strategy if not specified).",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--sample-size",
        type=int,
        default=1000,
        help="Sample size (rows) when sampling is active (default: 1000).",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--sample-seed",
        type=int,
        default=42,
        help="Random seed for sampling (default: 42).",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--sample-strategy",
        type=str,
        choices=[s.value for s in SamplingStrategy],
        default="head",
        help="Sampling strategy to use (default: head).",
    )

    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--parallel",
        action="store_true",
        help="Enable parallel execution (auto-detects CPU count if --workers not specified).",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "-j",
        "--workers",
        type=int,
        default=1,
        help="Number of parallel workers for ingestion and evaluation (default: 1).",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--degradation-mode",
        choices=["strict", "allow_partial"],
        default="allow_partial",
        help="Degradation mode: 'strict' (fail fast) or 'allow_partial' (continue on error). Default: allow_partial",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--retry-attempts",
        type=int,
        default=None,
        help="Number of retry attempts for remote sources (default: 3).",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--retry-delay",
        type=float,
        default=None,
        help="Initial delay in seconds between retries (default: 1.0).",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--health-port",
        type=int,
        help="Port to bind the health check server (enables health server if set).",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--explain",
        action="store_true",
        help="Show Polars query plan (explain) for each data source. Useful for debugging.",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--polars-threads",
        type=int,
        help="Set POLARS_MAX_THREADS (per process). Recommended to set this when using --workers > 1.",
    )
    exec_group.add_argument(
        "--override",
        dest="overrides",
        action="append",
        help="Override config values (key=value)",
    )
        "--streaming",
        action="store_true",
        help="Enable streaming mode for data processing (reduces memory usage for large datasets).",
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

    return parser
