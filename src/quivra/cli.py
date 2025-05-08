# src/quivra/cli.py

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, Optional
from typing import List as TypingList

import polars as pl
import yaml
from pydantic import ValidationError as PydanticValidationError
from tabulate import tabulate

# Import from other Quivra modules
from . import (
    evaluator,
    registry,
    views,
)
from .config import RootConfig
from .dag import build_dataset
from .errors import BuilderError, ConfigError, QuivraError

# Initialize logging early - Use the configured logger from log.py
from .log import logger, set_log_level

# Import the new metric loader
from .metric_loader import discover_and_load_all_metrics

# Guard the builder import
try:
    from .builder.interactive import run_interactive_builder

    BUILDER_AVAILABLE = True
except ImportError:
    logger.debug(
        "Optional dependency 'questionary' not found. Interactive builder disabled."
    )
    BUILDER_AVAILABLE = False


def load_configs_from_paths(paths: list[Path]) -> RootConfig:
    """Loads and merges configurations from multiple YAML file paths."""
    if not paths:
        raise ConfigError("No configuration file paths provided.")
    loaded_cfgs = []
    for p in paths:
        logger.info(f"Loading configuration from: {p}")
        if not p.is_file():
            raise ConfigError(f"Config file not found or not a file: {p}")
        try:
            yaml_content = p.read_text(encoding="utf-8")
            if not yaml_content.strip():
                logger.warning(
                    f"Config file {p} is empty. Treating as empty configuration."
                )
                loaded_cfgs.append(RootConfig())
                continue
            data = yaml.safe_load(yaml_content)
            loaded_cfgs.append(
                RootConfig() if data is None else RootConfig.model_validate(data)
            )
        except (yaml.YAMLError, PydanticValidationError, Exception) as e:
            err_type = type(e).__name__
            error_detail = (
                f"\n{e}" if isinstance(e, PydanticValidationError) else str(e)
            )
            raise ConfigError(
                f"Error loading/validating {p} ({err_type}): {error_detail}"
            ) from e

    if not loaded_cfgs:
        return RootConfig()
    return RootConfig.merge(*loaded_cfgs) if len(loaded_cfgs) > 1 else loaded_cfgs[0]


def run_pipeline(cfg: RootConfig, validate_only: bool = False) -> pl.DataFrame:
    """Builds datasets and runs estimators defined in the config."""
    datasets_cache: dict[str, pl.LazyFrame] = {}
    logger.info("Building datasets...")
    if not cfg.datasets:
        logger.warning("No datasets defined in configuration.")

    for ds_conf in cfg.datasets or []:
        try:
            datasets_cache[ds_conf.name] = build_dataset(ds_conf)
        except QuivraError as e:
            logger.error(
                f"Failed to build dataset '{ds_conf.name}': {e}. This dataset will be unavailable."
            )
        except Exception as e:
            logger.error(
                f"Unexpected error building dataset '{ds_conf.name}': {e}. This dataset will be unavailable.",
                exc_info=True,
            )

    if validate_only:
        failed_datasets = [
            ds.name for ds in (cfg.datasets or []) if ds.name not in datasets_cache
        ]
        if failed_datasets:
            error_msg = f"Validation failed: Could not build datasets: {', '.join(failed_datasets)}"
            logger.error(error_msg)
            raise ConfigError(error_msg)
        logger.info(
            "Configuration and dataset DAGs validated successfully. No execution requested (--validate-only)."
        )
        return pl.DataFrame()

    all_results: list[dict[str, Any]] = []
    logger.info("Running estimators...")
    if not cfg.estimators:
        logger.warning("No estimators defined in configuration.")

    for idx, est_config in enumerate(cfg.estimators or []):
        estimator_name = est_config.name
        dataset_name = est_config.dataset
        logger.info(
            f"Starting estimator {idx + 1}/{len(cfg.estimators or [])}: '{estimator_name}' on dataset '{dataset_name}'"
        )

        if dataset_name not in datasets_cache:
            logger.error(
                f"Dataset '{dataset_name}' for estimator '{estimator_name}' unavailable (failed build?). Skipping."
            )
            all_results.append(
                {
                    "estimator": estimator_name,
                    "metric": "DATASET_ERROR",
                    "value": f"Dataset '{dataset_name}' unavailable.",
                }
            )
            continue

        df_input = datasets_cache[dataset_name]
        input_schema = df_input.collect_schema()
        if not input_schema.names():
            logger.warning(
                f"Dataset '{dataset_name}' for estimator '{estimator_name}' is empty (no schema/columns). Skipping."
            )
            all_results.append(
                {
                    "estimator": estimator_name,
                    "metric": "EMPTY_DATASET_ERROR",
                    "value": f"Dataset '{dataset_name}' is empty.",
                }
            )
            continue

        try:
            view_iter = None
            view_type = est_config.view
            if view_type == "vertical-iter":
                if est_config.id_col is None or est_config.order_col is None:
                    raise ConfigError(
                        f"Estimator '{estimator_name}': id_col/order_col missing for vertical-iter."
                    )
                view_iter = views.vertical_iter(
                    df_input, est_config.id_col, est_config.order_col
                )
            elif view_type == "vertical-multi":
                view_iter = views.vertical_multi(df_input)
            elif view_type == "horizontal":
                if est_config.column_range is None:
                    raise ConfigError(
                        f"Estimator '{estimator_name}': column_range missing for horizontal."
                    )
                view_iter = views.horizontal(df_input, est_config.column_range)
            elif view_type == "impact":
                view_iter = views.impact(
                    df_input,
                    est_config.predictors,
                    est_config.targets,
                    est_config.group_by,
                )
            else:
                raise ConfigError(
                    f"Internal Error: Unknown view type '{view_type}' for estimator '{estimator_name}'."
                )

            estimator_results = evaluator.run(df_input, est_config, view_iter)

            for r_item in estimator_results:
                r_item["estimator"] = estimator_name
            all_results.extend(estimator_results)
            logger.info(
                f"Estimator '{estimator_name}' completed. Added {len(estimator_results)} result records."
            )

        except QuivraError as e:
            logger.error(
                f"Estimator '{estimator_name}' failed during view/evaluation: {e}"
            )
            all_results.append(
                {
                    "estimator": estimator_name,
                    "metric": "ESTIMATOR_ERROR",
                    "value": str(e),
                }
            )
        except Exception as e:
            logger.error(
                f"Unexpected error during estimator '{estimator_name}': {e}",
                exc_info=True,
            )
            all_results.append(
                {
                    "estimator": estimator_name,
                    "metric": "UNEXPECTED_ERROR",
                    "value": str(e),
                }
            )

    if not all_results and (cfg.estimators and len(cfg.estimators) > 0):
        logger.warning(
            "Pipeline run completed, but no results were generated by any estimator that ran."
        )
    elif not all_results:
        logger.info(
            "Pipeline run completed. No results were generated (no estimators defined or run)."
        )

    return pl.DataFrame(all_results) if all_results else pl.DataFrame()


def _print_available_metrics():
    """Prints available metrics found by the registry."""
    logger.info("Listing available metrics...")
    metrics_dict = registry.get_all_metrics()
    if not metrics_dict:
        print("\nNo metrics are currently registered.")
        return

    data_for_table = []
    # Sort by metric name for consistent output
    for name in sorted(metrics_dict.keys()):
        metric_callable_obj = metrics_dict[name]
        docstring = "No description available."
        # Try to get docstring from the wrapped object if possible
        actual_obj = getattr(metric_callable_obj, "__wrapped__", metric_callable_obj)
        if hasattr(actual_obj, "__doc__") and actual_obj.__doc__:
            docstring = actual_obj.__doc__
        elif (
            hasattr(actual_obj, "__class__")
            and hasattr(actual_obj.__class__, "__doc__")
            and actual_obj.__class__.__doc__
        ):
            # Fallback to class docstring if instance docstring is missing
            docstring = actual_obj.__class__.__doc__

        first_line = (
            docstring.strip().split("\n")[0]
            if docstring and docstring.strip()
            else "No description."
        )
        data_for_table.append((name, first_line))

    print("\nAvailable Metrics:")
    if data_for_table:
        print(
            tabulate(
                data_for_table, headers=["Metric Name", "Description"], tablefmt="grid"
            )
        )
    else:
        print("  (No metrics found or none had descriptions).")


def main():
    parser = argparse.ArgumentParser(
        prog="quivra",
        description="Quivra: Configurable Data Quality & Analysis Pipeline.",
        epilog="Example: python -m quivra -c config.yaml --out report.csv",
    )

    exec_group = parser.add_argument_group("Execution Options")
    exec_group.add_argument(
        "-c",
        "--config",
        action="append",
        type=Path,
        help="Path to YAML config file(s). Repeatable for merging.",
    )
    exec_group.add_argument("--out", type=Path, help="Output CSV file path.")
    exec_group.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate config and DAGs, do not run metrics.",
    )

    util_group = parser.add_argument_group("Utility Options")
    util_group.add_argument(
        "--list-metrics", action="store_true", help="List registered metrics and exit."
    )
    util_group.add_argument(
        "--build-config",
        type=Path,
        nargs="?",
        const=True,
        help="Start interactive config builder. Optional: path to load/save.",
    )
    util_group.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        default=None,  # Default is handled by log.py based on .env or DEFAULT_LOG_LEVEL
        help="Override configured logging level.",
    )
    util_group.add_argument(
        "--version",
        action="version",
        version="%(prog)s 0.4.0",  # Make sure this matches pyproject.toml
    )

    args = parser.parse_args()

    # --- Set Log Level (if provided via CLI) ---
    # This now calls the function defined in log.py
    if args.log_level:
        set_log_level(args.log_level)

    # --- Load Config (needed for metric discovery if config-based paths are used) ---
    final_config: RootConfig | None = None
    if args.config:
        try:
            final_config = load_configs_from_paths(args.config)
        except QuivraError as e:
            logger.critical(f"Configuration Error: {e}", exc_info=False)
            print(f"\nERROR: {e}", file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            logger.critical(
                f"An unexpected critical error occurred during config loading: {e}",
                exc_info=True,
            )
            print(f"\nCRITICAL ERROR during config loading: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        # If no config specified, create a default empty one,
        # unless a utility action that doesn't need config is requested.
        if not (args.list_metrics or args.build_config):
            parser.error("Argument -c/--config is required for pipeline execution.")
        final_config = RootConfig()

    # --- Load Metrics using the new centralized loader ---
    # Pass the loaded config (even if empty) for potential 'metric_packages' key
    discover_and_load_all_metrics(current_config=final_config)

    # --- Handle Utility Modes ---
    if args.list_metrics:
        _print_available_metrics()
        sys.exit(0)

    if args.build_config:
        if not BUILDER_AVAILABLE:
            logger.error(
                "Interactive builder unavailable: 'questionary' dependency likely missing. Install with 'pip install quivra[builder]' or 'pip install questionary'."
            )
            print(
                "\nERROR: Interactive builder requires 'questionary'. Please install it.",
                file=sys.stderr,
            )
            sys.exit(1)
        builder_path = (
            args.build_config if isinstance(args.build_config, Path) else None
        )
        try:
            run_interactive_builder(builder_path)
        except BuilderError as be:
            logger.error(f"Builder Error: {be}", exc_info=True)
            print(f"\nBuilder Error: {be}", file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            logger.error(f"Unexpected Builder Error: {e}", exc_info=True)
            print(f"\nUnexpected Builder Error: {e}", file=sys.stderr)
            sys.exit(1)
        sys.exit(0)

    # If we got here, we are running the pipeline, so config must have been loaded.
    if not final_config:  # Should technically be unreachable due to earlier check
        logger.critical("Configuration was not loaded successfully. Exiting.")
        sys.exit(1)

    # --- Run Pipeline ---
    try:
        logger.info("Starting pipeline run...")
        results_df = run_pipeline(final_config, validate_only=args.validate_only)

        if args.validate_only:
            # Log message already printed by run_pipeline
            logger.info("Validation successful.")  # Reiterate for clarity
            sys.exit(0)

        if results_df.is_empty():
            logger.info(
                "Pipeline finished successfully, but no results were generated."
            )
        elif args.out:
            output_path = args.out
            logger.info(
                f"Writing {results_df.height} result records to CSV: {output_path}"
            )
            try:
                output_path.parent.mkdir(parents=True, exist_ok=True)
                results_df.write_csv(output_path)
                logger.info(f"Successfully wrote results to {output_path}")
            except Exception as write_err:
                logger.error(
                    f"Failed to write output CSV to {output_path}: {write_err}",
                    exc_info=True,
                )
                print(
                    f"\nERROR: Failed to write output file: {write_err}",
                    file=sys.stderr,
                )
                sys.exit(1)
        else:
            logger.info("Displaying results in console:")
            try:
                # Use a more robust table format that handles multi-line errors better
                print(
                    tabulate(
                        results_df, headers="keys", tablefmt="psql", showindex=False
                    )
                )
            except Exception as tabulate_err:
                logger.error(
                    f"Failed to tabulate results for console output: {tabulate_err}",
                    exc_info=True,
                )
                # Fallback to simple print if tabulate fails
                print(
                    "\nERROR: Failed to format results table. Printing raw DataFrame:"
                )
                print(results_df)
                sys.exit(1)
        sys.exit(0)

    except QuivraError as e:
        logger.critical(f"Quivra Error: {e}", exc_info=False)
        print(f"\nERROR: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        logger.critical(f"An unexpected critical error occurred: {e}", exc_info=True)
        print(f"\nCRITICAL ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
