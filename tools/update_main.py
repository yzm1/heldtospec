from pathlib import Path

content = r'''# src/quivra/cli/main.py
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Optional, List

import polars as pl

from ..cancellation import CancellationToken
from ..config import RootConfig
from ..config.loader import load_configs_from_paths
from ..dry_run import DryRunConfig, DryRunExecutor, DryRunLevel
from ..errors import ExitCode, QuivraError, ConfigError
from ..execution.orchestrator import run_pipeline as orchestrator_run_pipeline
from ..health import HealthServer, HealthStatus, ServiceState
from ..log import configure_logging, logger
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

# CLI subcommands and helpers
try:
    from .contract import register_contract_commands, handle_contract_command
except ImportError:
    pass

from .create_plugin import register_create_plugin_commands, handle_create_plugin_command
from .diff import register_diff_commands, handle_diff_command
from .errors import format_config_error, format_data_error, print_error
from .formatting import print_execution_plan
from .generate import register_generate_commands, handle_generate_command
from .infer import register_infer_commands, handle_infer_command
from .init import register_init_commands, handle_init_command
from .introspection import print_available_metrics
from .lineage import register_lineage_commands, handle_lineage_command
from .migrate import register_migrate_commands, handle_migrate_command
from .output import OutputFormat, output_results
from .parser import create_parser
from .plugins import register_plugins_commands, handle_plugins_command
from .profile import register_profile_commands, handle_profile_command
from .signals import SignalHandler
from .watch import register_watch_commands, handle_watch_command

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
    configure_logging(args.log_level, args.log_file)

    # Global signal handler token
    token = CancellationToken()

    try:
        with SignalHandler(token):
            # 1. Discover metrics
            # Note: discover_and_load_all_metrics signature: (extra_plugin_dirs: list[Path] | None = None)
            discover_and_load_all_metrics()

            # 2. Dispatch commands
            if args.command == "init":
                return handle_init_command(args).value
            elif args.command == "infer":
                return handle_infer_command(args).value
            elif args.command == "generate":
                return handle_generate_command(args).value
            elif args.command == "diff":
                return handle_diff_command(args).value
            elif args.command == "profile":
                return handle_profile_command(args).value
            elif args.command == "watch":
                return handle_watch_command(args, token).value
            elif args.command == "plugins":
                return handle_plugins_command(args).value
            elif args.command == "lineage":
                return handle_lineage_command(args).value
            elif args.command == "contract":
                return handle_contract_command(args).value
            elif args.command == "migrate":
                return handle_migrate_command(args).value
            elif args.command == "create-plugin":
                return handle_create_plugin_command(args).value
            
            # 3. Pipeline Execution (Default)
            if not args.config:
                if args.list_metrics:
                    print_available_metrics(args.json)
                    return ExitCode.SUCCESS.value
                
                # No command and no config -> Show help
                parser.print_help()
                return ExitCode.SUCCESS.value

            # Load Configs
            try:
                config = load_configs_from_paths(args.config, args.overrides)
            except ConfigError as e:
                print_error(f"Configuration Error: {e}")
                return ExitCode.CONFIG_ERROR.value
            except Exception as e:
                # Fallback for unexpected setup errors
                print_error(f"Failed to load configuration: {e}")
                return ExitCode.CONFIG_ERROR.value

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
                    degradation_mode=args.degradation,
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

                return exit_code.value

            finally:
                if health:
                    health.stop()
                cleanup_registry()

    except KeyboardInterrupt:
        logger.warning("Pipeline interrupted by user.")
        return ExitCode.INTERRUPTED.value
    except QuivraError as e:
        print_error(str(e))
        return e.exit_code.value
    except Exception as e:
        logger.exception("Unexpected error")
        print_error(f"Unexpected error: {e}")
        return ExitCode.UNKNOWN_ERROR.value

if __name__ == "__main__":
    sys.exit(main())
'''

Path("src/quivra/cli/main.py").write_text(content, encoding="utf-8")
print("Successfully overwrote src/quivra/cli/main.py")
