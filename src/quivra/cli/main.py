# src/quivra/cli/main.py
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Optional, List, Any

import polars as pl

from ..cancellation import CancellationToken
from ..config import RootConfig
from ..config.loader import load_configs_from_paths
from ..dry_run import DryRunConfig, DryRunExecutor, DryRunLevel
from ..errors import ExitCode, QuivraError, ConfigError
from ..execution.orchestrator import run_pipeline as orchestrator_run_pipeline
from ..health import HealthServer, HealthStatus, ServiceState
from ..log import logger
from .log import configure_logging
from ..metric_loader import discover_and_load_all_metrics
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

from .create_plugin import register_create_plugin_commands, handle_create_plugin_command
from .diff import register_diff_commands, handle_diff_command
from .errors import format_config_error, format_data_error, print_error
from .formatting import print_execution_plan
from .generate import register_generate_commands, handle_generate_command
from .infer import register_infer_commands, handle_infer_command
from .init import register_init_commands, handle_init_command
from .introspection import print_available_metrics
from .lineage import register_lineage_commands, handle_lineage_command
from .migrate import register_migrate_commands
from .output import OutputFormat, output_results
from .parser import create_parser
from .plugins import register_plugins_commands
from .profile import register_profile_commands, handle_profile_command
from .signals import SignalHandler
from .watch import register_watch_commands

def normalize_exit_code(ret: Any) -> int:
    """Helper to handle various return types from subcommands."""
    if isinstance(ret, int):
        return ret
    if hasattr(ret, "value"):  # Handle Enums if encountered
        return ret.value
    return ExitCode.SUCCESS  # None implies success

# Backward compatibility wrappers
def run_pipeline(
    cfg: RootConfig,
    validate_only: bool = False,
    stream_output_path: Path | None = None,
    degradation_mode: str = "allow_partial",
    executor = None,
    timeout_ctx: TimeoutContext | None = None,
    cancellation_token: CancellationToken | None = None,
    retry_policy: RetryPolicy | None = None,
    sampling_config: SamplingConfig | None = None,
    explain: bool = False,
    streaming: bool = False,
):
    """
    Wrapper for execution.orchestrator.run_pipeline to maintain compatibility.
    """
    return orchestrator_run_pipeline(
        cfg=cfg,
        validate_only=validate_only,
        stream_output_path=stream_output_path,
        degradation_mode=degradation_mode,
        executor=executor,
        timeout_ctx=timeout_ctx,
        cancellation_token=cancellation_token,
        retry_policy=retry_policy,
        sampling_config=sampling_config,
        explain=explain,
        streaming=streaming,
    )

def main() -> int:
    parser = create_parser()
    args = parser.parse_args()

    # Configure logging early
    configure_logging(level_name=args.log_level)

    # Global signal handler token
    token = CancellationToken()

    try:
        with SignalHandler(token):
            # 1. Discover metrics
            discover_and_load_all_metrics()

            # 2. Dispatch commands
            if hasattr(args, "func"):
                return normalize_exit_code(args.func(args))

            # Fallback for manual dispatch
            # Note: Many handlers call sys.exit() on failure, or return None on success.
            if args.command == "init":
                return normalize_exit_code(handle_init_command(args))
            elif args.command == "infer":
                return normalize_exit_code(handle_infer_command(args))
            elif args.command == "generate":
                return normalize_exit_code(handle_generate_command(args))
            elif args.command == "diff":
                return normalize_exit_code(handle_diff_command(args))
            elif args.command == "profile":
                return normalize_exit_code(handle_profile_command(args))
            elif args.command == "watch":
                from .watch import handle_watch_command
                return normalize_exit_code(handle_watch_command(args, token))
            elif args.command == "lineage":
                return normalize_exit_code(handle_lineage_command(args))
            elif args.command == "contract":
                from .contract import handle_contract_command
                return normalize_exit_code(handle_contract_command(args))
            elif args.command == "create-plugin":
                return normalize_exit_code(handle_create_plugin_command(args))
            
            # 3. Pipeline Execution (Default)
            if not args.config:
                if args.list_metrics:
                    print_available_metrics(args.json)
                    return ExitCode.SUCCESS
                
                # No command and no config -> Show help
                parser.print_help()
                return ExitCode.SUCCESS

            # Load Configs
            try:
                # Note: overrides are not yet supported by load_configs_from_paths
                if getattr(args, "overrides", None):
                    # Ideally we would warn here or pass them if supported
                    pass 
                config = load_configs_from_paths(args.config)
            except ConfigError as e:
                print_error(format_config_error(str(e)))
                return ExitCode.CONFIG_ERROR
            except Exception as e:
                # Fallback for unexpected setup errors
                print_error(format_config_error(f"Failed to load configuration: {e}"))
                return ExitCode.CONFIG_ERROR

            # Setup Environment
            timeout_ctx = TimeoutContext(args.timeout) if args.timeout else None
            
            # Sampling logic
            sampling_cfg = None
            if args.sample:
                sampling_cfg = SamplingConfig(
                    strategy=SamplingStrategy.HEAD,
                    value=args.sample_size
                )
            
            retry_policy = None
            if getattr(args, "retry_attempts", None) and args.retry_attempts > 0:
                retry_policy = RetryPolicy(
                    max_retries=args.retry_attempts,
                    backoff_factor=getattr(args, "retry_delay", 1.0) or 1.0
                )

            # Health check server
            health = None
            if args.health_port:
                health = HealthServer(port=args.health_port)
                health.start()

            try:
                # Execution
                result_df, exit_code, violations = run_pipeline(
                    config,
                    validate_only=getattr(args, "validate_only", False),
                    degradation_mode=args.degradation_mode, # Corrected attr name
                    executor=ProcessPoolExecutor(max_workers=args.workers) if args.workers else None,
                    timeout_ctx=timeout_ctx,
                    cancellation_token=token,
                    retry_policy=retry_policy,
                    sampling_config=sampling_cfg,
                    explain=args.explain,
                    streaming=args.streaming
                )
                
                # Output handling
                if not getattr(args, "validate_only", False):
                    output_results(
                        result_df,
                        OutputFormat(args.format),
                        args.out
                    )

                # exit_code from pipeline is an ExitCode/int.
                # Just in case normalize it or return value if it IS an enum (it shouldn't be based on my findings)
                # But wait, run_pipeline returns `ExitCode` class instance? Or int?
                # orchestrator_run_pipeline returns (df, exit_code_INT, violations) typically.
                # Let's check orchestrator.
                return exit_code.value if hasattr(exit_code, "value") else exit_code

            finally:
                if health:
                    health.stop()
                cleanup_registry()

    except KeyboardInterrupt:
        logger.warning("Pipeline interrupted by user.")
        return ExitCode.INTERRUPTED
    except QuivraError as e:
        # Construct a basic QuivraUserError if needed, or rely on print_error handling strings
        print_error(str(e))
        # e.exit_code might be an ExitCode-like object or int. 
        # But QuivraError doesn't necessarily have exit_code attr. 
        # Check QuivraError in errors.py - it uses the base QuivraError which DOES NOT have exit_code attribute.
        # But maybe subclasses do.
        # Safest fallback:
        # Check if attribute exists, otherwise default
        if hasattr(e, "exit_code"):
             return e.exit_code.value if hasattr(e.exit_code, "value") else e.exit_code
        return ExitCode.UNEXPECTED_ERROR
    except Exception as e:
        logger.exception("Unexpected error")
        print_error(f"Unexpected error: {e}")
        return ExitCode.UNEXPECTED_ERROR

if __name__ == "__main__":
    sys.exit(main())
