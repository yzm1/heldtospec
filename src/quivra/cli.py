# src/quivra/cli.py

import argparse
import sys
from pathlib import Path
from typing import (  # Keep List for Pydantic compatibility if needed elsewhere
    Any,
    Optional,
    Set,
)
from typing import List as TypingList

import polars as pl
import yaml
from pydantic import ValidationError as PydanticValidationError
from tabulate import tabulate

from . import registry
from .capabilities import ViewCapability
from .config import AnalysisTask, RootConfig
from .dag import build_dataset
from .errors import BuilderError, ConfigError, MetricError, QuivraError
from .evaluator import run_analysis_task
from .log import logger, set_log_level
from .metric_loader import discover_and_load_all_metrics
from .view_strategies import get_view_strategy_instance

try:
    from .builder.interactive import run_interactive_builder

    BUILDER_AVAILABLE = True
except ImportError:
    BUILDER_AVAILABLE = False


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


def _validate_metric_capabilities(
    task_config: AnalysisTask, strategy_capabilities: set[ViewCapability]
):
    all_metrics_in_task = set(task_config.default_metrics)
    for rule in task_config.column_metrics:
        all_metrics_in_task.update(rule.metrics)

    for metric_name in all_metrics_in_task:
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


def run_pipeline(cfg: RootConfig, validate_only: bool = False) -> pl.DataFrame:
    data_sources_cache: dict[str, pl.LazyFrame] = {}
    logger.info("Building data sources...")
    if not cfg.data_sources:
        logger.warning("No data sources defined.")
    for ds_def in cfg.data_sources or []:
        try:
            data_sources_cache[ds_def.name] = build_dataset(ds_def)
        except QuivraError as e:
            logger.error(f"Failed to build data source '{ds_def.name}': {e}.")
        except Exception as e:
            logger.error(
                f"Unexpected error building DS '{ds_def.name}': {e}.", exc_info=True
            )

    logger.info("Validating AnalysisTask configurations and metric compatibility...")
    for task_config in cfg.analysis_tasks or []:
        if task_config.data_source_name not in data_sources_cache:
            msg = f"DS '{task_config.data_source_name}' for Task '{task_config.name}' unavailable."
            if validate_only:
                raise ConfigError(msg)
            logger.error(msg + " Task will be skipped.")
            continue
        input_df_val = data_sources_cache[task_config.data_source_name]
        avail_cols = input_df_val.collect_schema().names()
        try:
            strategy = get_view_strategy_instance(task_config.data_view_strategy)
            _ = strategy.get_validated_options(task_config, avail_cols)
            _validate_metric_capabilities(task_config, strategy.provides_capabilities)
            logger.info(
                f"Task '{task_config.name}' (strategy: '{task_config.data_view_strategy}') validated."
            )
        except (
            ConfigError
        ) as e:  # Catch config errors from strategy or metric validation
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
        return pl.DataFrame()

    all_results: list[dict[str, Any]] = []
    logger.info("Running analysis tasks...")
    if not cfg.analysis_tasks:
        logger.warning("No analysis tasks for execution.")

    for idx, task_config in enumerate(cfg.analysis_tasks or []):
        task_name, ds_name, strat_name = (
            task_config.name,
            task_config.data_source_name,
            task_config.data_view_strategy,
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
        df_input, avail_cols = (
            data_sources_cache[ds_name],
            data_sources_cache[ds_name].collect_schema().names(),
        )
        try:
            strategy = get_view_strategy_instance(strat_name)
            # It's good practice to re-validate before execution, even if validate_only was run.
            # This catches issues if the state changed or if validate_only was skipped.
            val_strat_opts = strategy.get_validated_options(task_config, avail_cols)
            _validate_metric_capabilities(task_config, strategy.provides_capabilities)

            iterator = strategy.generate_slices(df_input, task_config, val_strat_opts)
            task_res = run_analysis_task(task_config, df_input, iterator)
            for r in task_res:
                r["analysis_task"] = task_name
            all_results.extend(task_res)
            logger.info(f"Task '{task_name}' completed. Added {len(task_res)} results.")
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
            logger.error(f"Unexpected error for Task '{task_name}': {e}", exc_info=True)
            all_results.append(
                {
                    "analysis_task": task_name,
                    "metric": "UNEXPECTED_TASK_ERROR",
                    "value": str(e),
                }
            )

    if not all_results and cfg.analysis_tasks:
        logger.warning("Pipeline run: no results generated.")
    elif not all_results:
        logger.info("Pipeline run: no results (no tasks defined/run).")
    return pl.DataFrame(all_results) if all_results else pl.DataFrame()


def _print_available_metrics():
    logger.info("Listing available metrics...")
    metrics_dict = registry.get_all_metrics()
    if not metrics_dict:
        print("\nNo metrics registered.")
        return
    data = []
    for name in sorted(metrics_dict.keys()):
        metric_call = metrics_dict[name]
        orig_item = getattr(metric_call, "__wrapped__", metric_call)
        doc = getattr(orig_item, "__doc__", "No description.")
        first_line = (
            doc.strip().split("\n")[0] if doc and doc.strip() else "No description."
        )
        req_caps = getattr(orig_item, "requires_capabilities", set())
        caps_str = (
            ", ".join(sorted([str(c.name) for c in req_caps])) if req_caps else "None"
        )
        data.append((name, first_line, caps_str))
    print("\nAvailable Metrics:")
    if data:
        print(
            tabulate(
                data,
                headers=["Name", "Description", "Required Capabilities"],
                tablefmt="grid",
            )
        )
    else:
        print("  (No metrics found).")


def main():
    parser = argparse.ArgumentParser(
        prog="quivra",
        description="Quivra Pipeline.",
        epilog="Example: python -m quivra -c config.yaml",
    )
    exec_group = parser.add_argument_group("Execution")
    exec_group.add_argument(
        "-c", "--config", action="append", type=Path, help="Path to YAML config(s)."
    )
    exec_group.add_argument("--out", type=Path, help="Output CSV path.")
    exec_group.add_argument(
        "--validate-only", action="store_true", help="Validate config and exit."
    )
    util_group = parser.add_argument_group("Utility")
    util_group.add_argument("--list-metrics", action="store_true", help="List metrics.")
    util_group.add_argument(
        "--build-config", type=Path, nargs="?", const=True, help="Interactive builder."
    )
    util_group.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        default=None,
    )
    util_group.add_argument("--version", action="version", version="%(prog)s 0.6.0")
    args = parser.parse_args()

    if args.log_level:
        set_log_level(args.log_level)
    final_config: RootConfig | None = None
    if args.config:
        try:
            final_config = load_configs_from_paths(args.config)
        except QuivraError as e:
            logger.critical(f"Config Error: {e}")
            print(f"\nERROR: {e}", file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            logger.critical(f"Config load error: {e}", exc_info=True)
            print(f"\nCRITICAL: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        if not (args.list_metrics or args.build_config):
            parser.error("-c/--config required for pipeline execution.")
        final_config = RootConfig()

    discover_and_load_all_metrics(current_config=final_config)
    if args.list_metrics:
        _print_available_metrics()
        sys.exit(0)
    if args.build_config:
        if not BUILDER_AVAILABLE:
            logger.error("Builder unavailable: 'questionary' missing.")
            print("\nERROR: Builder needs 'questionary'.", file=sys.stderr)
            sys.exit(1)
        try:
            run_interactive_builder(
                args.build_config if isinstance(args.build_config, Path) else None
            )
        except BuilderError as be:
            logger.error(f"Builder Error: {be}", exc_info=True)
            print(f"\nBuilder Error: {be}", file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            logger.error(f"Unexpected Builder Error: {e}", exc_info=True)
            print(f"\nBuilder Error: {e}", file=sys.stderr)
            sys.exit(1)
        sys.exit(0)
    if not final_config:
        logger.critical("Config not loaded.")
        sys.exit(1)

    try:
        logger.info("Starting Quivra pipeline...")
        results_df = run_pipeline(final_config, validate_only=args.validate_only)
        if args.validate_only:
            logger.info("Pipeline validation successful.")
            sys.exit(0)
        if results_df.is_empty():
            logger.info("Pipeline finished. No results.")
        elif args.out:
            logger.info(f"Writing {results_df.height} results to {args.out}")
            try:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                results_df.write_csv(args.out)
                logger.info(f"Results saved to {args.out}")
            except Exception as e:
                logger.error(f"Failed to write CSV: {e}", exc_info=True)
                print(f"\nERROR writing output: {e}", file=sys.stderr)
                sys.exit(1)
        else:
            logger.info("Displaying results:")
            cols_to_display = results_df.columns
            if (
                "analysis_task" in cols_to_display
            ):  # Ensure 'analysis_task' is first for readability
                cols_to_display = ["analysis_task"] + [
                    c for c in cols_to_display if c != "analysis_task"
                ]
            print(
                tabulate(
                    results_df.select(cols_to_display),
                    headers="keys",
                    tablefmt="psql",
                    showindex=False,
                )
            )
        sys.exit(0)
    except QuivraError as e:
        logger.critical(f"Quivra Error: {e}")
        print(f"\nERROR: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        logger.critical(f"Unexpected critical error: {e}", exc_info=True)
        print(f"\nCRITICAL ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
