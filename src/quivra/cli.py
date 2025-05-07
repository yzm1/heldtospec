# --- src/quivra/cli.py ---

import argparse
import importlib
import pkgutil
import sys
from pathlib import Path
from typing import Any  # Python typing
from typing import Dict  # Python typing
from typing import List as TypingList  # Python typing

import polars as pl
import yaml
from tabulate import tabulate

# Initialize logging early - must be first quivra import if others use logger
from . import log

logger = log.logger

# Import other quivra modules after logging is set up
from pydantic import ValidationError as PydanticValidationError

from . import evaluator
from . import registry
from . import views
from .config import RootConfig
from .dag import build_dataset
from .errors import BuilderError
from .errors import ConfigError
from .errors import QuivraError

# Guard the builder import - check availability later
try:
    from .builder.interactive import run_interactive_builder

    BUILDER_AVAILABLE = True
except ImportError:
    logger.debug(
        "Optional dependency 'questionary' not found. Interactive builder disabled."
    )
    BUILDER_AVAILABLE = False


def _load_builtin_metrics():
    """Dynamically loads modules from the 'metrics' package and registers metrics."""
    logger.debug("Attempting to load built-in metrics from 'metrics' package...")
    try:
        # This assumes 'metrics' is a package relative to 'quivra' or in PYTHONPATH
        # Adjust if using a different structure (e.g., top-level metrics)
        import metrics as metrics_pkg_root  # Needs metrics package at same level as quivra package

        if not hasattr(metrics_pkg_root, "__path__"):
            logger.warning(
                f"'metrics' module ({metrics_pkg_root}) is not a package. Cannot auto-load metrics."
            )
            return

        prefix = metrics_pkg_root.__name__ + "."
        logger.debug(
            f"Walking package: {metrics_pkg_root.__name__} from {metrics_pkg_root.__path__}"
        )

        modules_loaded = 0
        # Use '_' for unused 'importer' variable
        for _, modname, ispkg in pkgutil.walk_packages(
            path=metrics_pkg_root.__path__,
            prefix=prefix,
            onerror=lambda name: logger.warning(
                f"Error accessing metrics module {name}"
            ),
        ):
            if ispkg:
                # Optionally recursively load subpackages if needed, or just skip
                logger.debug(f"Skipping subpackage import: {modname}")
                continue
            try:
                logger.debug(f"Attempting import: {modname}")
                importlib.import_module(modname)
                modules_loaded += 1
                # logger.debug(f"Successfully imported: {modname}") # Reduce noise
            except ImportError as ie:
                # Check for optional dependencies
                missing_pkg = None
                opts = {
                    "openai": "llm",
                    "anthropic": "llm",
                    "transformers": "ml",
                    "torch": "ml",
                    "sklearn": "ml",
                    "requests": "network",
                }
                for pkg_name, extra in opts.items():
                    # Check common import error messages
                    if f"No module named '{pkg_name}'" in str(
                        ie
                    ) or f"cannot import name '{pkg_name}'" in str(ie):
                        missing_pkg = pkg_name
                        logger.warning(
                            f"Skipping import of '{modname}': Optional dependency '{missing_pkg}' missing. Use: pip install quivra[{extra}]"
                        )
                        break
                if not missing_pkg:  # Other import error
                    logger.error(
                        f"Import error in '{modname}': {ie}", exc_info=False
                    )  # Log less verbosely
            except Exception as e:
                logger.error(
                    f"Failed to import/register metrics from '{modname}': {e}",
                    exc_info=True,
                )

        if modules_loaded == 0:
            logger.info("No metric modules found or loaded in 'metrics' package.")

    except ModuleNotFoundError:
        logger.warning(
            "Top-level 'metrics' package not found. No built-in metrics loaded. Ensure 'metrics/__init__.py' exists and is in PYTHONPATH."
        )
    except Exception as e:
        logger.error(f"Unexpected error during metrics loading: {e}", exc_info=True)

    final_metrics = registry.get_all_metrics()
    if not final_metrics:
        logger.warning("No metrics registered after loading attempts.")
    else:
        logger.info(f"Registered metrics: {list(final_metrics.keys())}")


def load_configs_from_paths(paths: TypingList[Path]) -> RootConfig:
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
            if not yaml_content.strip():  # Handle completely empty file
                logger.warning(
                    f"Config file {p} is empty. Treating as empty configuration."
                )
                loaded_cfgs.append(RootConfig())
                continue
            data = yaml.safe_load(yaml_content)
            # Handle case where YAML loads as None (e.g., file just contains '---')
            loaded_cfgs.append(
                RootConfig() if data is None else RootConfig.model_validate(data)
            )
        except (yaml.YAMLError, PydanticValidationError, Exception) as e:
            err_type = type(e).__name__
            # Improve error message for Pydantic errors
            error_detail = (
                f"\n{e}" if isinstance(e, PydanticValidationError) else str(e)
            )
            raise ConfigError(
                f"Error loading/validating {p} ({err_type}): {error_detail}"
            ) from e

    # Merge configs if multiple were loaded
    return RootConfig.merge(*loaded_cfgs) if len(loaded_cfgs) > 1 else loaded_cfgs[0]


def run_pipeline(cfg: RootConfig, validate_only: bool = False) -> pl.DataFrame:
    """Builds datasets and runs estimators defined in the config."""
    datasets_cache: Dict[str, pl.LazyFrame] = {}
    logger.info("Building datasets...")
    if not cfg.datasets:
        logger.warning("No datasets defined in configuration.")

    # Build all datasets first
    for ds_conf in cfg.datasets:
        try:
            datasets_cache[ds_conf.name] = build_dataset(ds_conf)
        except QuivraError as e:  # Catch specific Quivra errors
            logger.error(
                f"Failed to build dataset '{ds_conf.name}': {e}. This dataset will be unavailable."
            )
        except Exception as e:  # Catch unexpected errors during build
            logger.error(
                f"Unexpected error building dataset '{ds_conf.name}': {e}. This dataset will be unavailable.",
                exc_info=True,
            )

    if validate_only:
        # Check if any dataset failed to build during validation
        failed_datasets = [
            ds.name for ds in cfg.datasets if ds.name not in datasets_cache
        ]
        if failed_datasets:
            logger.error(
                f"Validation failed: Could not build datasets: {', '.join(failed_datasets)}"
            )
            # Optionally raise an error or return specific status
            raise ConfigError(
                f"Validation failed: Could not build datasets: {', '.join(failed_datasets)}"
            )
        logger.info(
            "Configuration and dataset DAGs validated successfully. No execution requested (--validate-only)."
        )
        return pl.DataFrame()  # Return empty Polars DataFrame

    all_results: TypingList[Dict[str, Any]] = []
    logger.info("Running estimators...")
    if not cfg.estimators:
        logger.warning("No estimators defined in configuration.")

    # Run each estimator
    for idx, est_config in enumerate(cfg.estimators):
        estimator_name = est_config.name
        dataset_name = est_config.dataset
        logger.info(
            f"Starting estimator {idx + 1}/{len(cfg.estimators)}: '{estimator_name}' on dataset '{dataset_name}'"
        )

        # Check if required dataset is available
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
        # Check if dataset is truly empty (no schema) - might happen if load_file returned empty LF
        if df_input.schema == {}:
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
            # --- Get the appropriate view iterator ---
            view_iter = None
            view_type = est_config.view
            if view_type == "vertical-iter":
                # Runtime check for required args (Pydantic checks at load time)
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
                # Predictors/targets presence checked by Pydantic
                view_iter = views.impact(
                    df_input,
                    est_config.predictors,
                    est_config.targets,
                    est_config.group_by,
                )
            else:
                # Should be caught by Pydantic Literal validation
                raise ConfigError(
                    f"Internal Error: Unknown view type '{view_type}' for estimator '{estimator_name}'."
                )

            # --- Run the evaluator for this estimator ---
            estimator_results = evaluator.run(df_input, est_config, view_iter)

            # Add estimator name to each result record
            for r in estimator_results:
                r["estimator"] = estimator_name
            all_results.extend(estimator_results)
            logger.info(
                f"Estimator '{estimator_name}' completed. Added {len(estimator_results)} result records."
            )

        except QuivraError as e:  # Catch known errors from views or evaluator
            logger.error(
                f"Estimator '{estimator_name}' failed during view/evaluation: {e}"
            )
            # Record a specific error for this estimator run
            all_results.append(
                {
                    "estimator": estimator_name,
                    "metric": "ESTIMATOR_ERROR",
                    "value": str(e),
                }
            )
        except Exception as e:  # Catch unexpected errors during estimator processing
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

    # --- Final Result Aggregation ---
    if not all_results:
        logger.info(
            "Pipeline run completed. No results were generated by any estimator."
        )
        return pl.DataFrame()  # Return empty Polars DataFrame

    # Convert list of dicts to Polars DataFrame
    try:
        final_df = pl.DataFrame(all_results)
        # Attempt to cast 'value' column more specifically if possible, handle mixed types
        # This might be complex if 'value' contains dicts, numbers, strings, errors
        # Example: Cast simple numerics if possible, leave others as object/string
        # final_df = final_df.with_columns(
        #     pl.col("value").cast(pl.Float64, strict=False).alias("value_numeric")
        # )
    except Exception as df_creation_error:
        logger.error(
            f"Failed to create final results DataFrame: {df_creation_error}",
            exc_info=True,
        )
        # Fallback: return partial data or raise error? For now, log and return potentially incomplete frame
        final_df = pl.DataFrame(all_results)  # Try again without casting

    return final_df


def _print_available_metrics():
    """Prints available metrics found by the registry."""
    logger.info("Listing available metrics...")
    metrics_dict = registry.get_all_metrics()
    if not metrics_dict:
        print("\nNo metrics are currently registered.")
        return

    # Prepare data for tabulation
    data_for_table = []
    for name, metric_callable in metrics_dict.items():
        docstring = "No description available."
        # Try to get docstring from the original object if wrapped
        actual_obj = getattr(metric_callable, "__wrapped__", metric_callable)
        # Check class docstring first if it's an instance
        if (
            not isinstance(actual_obj, type)
            and hasattr(actual_obj, "__class__")
            and hasattr(actual_obj.__class__, "__doc__")
        ):
            class_doc = actual_obj.__class__.__doc__
            if class_doc:
                docstring = class_doc
        # Fallback to object's own docstring
        elif hasattr(actual_obj, "__doc__"):
            obj_doc = actual_obj.__doc__
            if obj_doc:
                docstring = obj_doc

        # Get first line of docstring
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
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="quivra",
        description="Quivra: Configurable Data Quality & Analysis Pipeline.",
        epilog="Example: python -m quivra -c config.yaml --out report.csv",
    )

    # --- Argument Groups ---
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
        default=None,
        help="Override configured logging level (from .env or default).",
    )
    util_group.add_argument(
        "--version", action="version", version="%(prog)s 1.3.0"
    )  # Keep version consistent

    args = parser.parse_args()

    # --- Set Log Level ---
    if args.log_level:
        level_val = getattr(log.logging, args.log_level, None)
        if isinstance(level_val, int):
            logger.setLevel(level_val)
            logger.info(f"Log level set to {args.log_level} via CLI argument.")
        else:  # Should be caught by choices, but safeguard
            logger.warning(f"Invalid --log-level '{args.log_level}' provided. Ignored.")

    # --- Load Metrics ---
    # Do this early as it's needed for list/build/run
    _load_builtin_metrics()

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
        # Determine path for builder (None if only flag was given)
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
        sys.exit(0)  # Exit after builder runs

    # --- Check Config for Pipeline Execution ---
    if not args.config:
        parser.error(
            "Argument -c/--config is required for pipeline execution."
        )  # Use parser.error

    # --- Run Pipeline ---
    try:
        logger.info(f"Loading configuration from: {args.config}")
        final_config = load_configs_from_paths(args.config)

        logger.info("Starting pipeline run...")
        results_df = run_pipeline(final_config, validate_only=args.validate_only)

        if args.validate_only:
            logger.info("Validation successful.")
            sys.exit(0)  # Successful validation exit

        # --- Handle Output ---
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
                sys.exit(1)  # Exit with error if output fails
        else:
            # Print results to console using tabulate
            logger.info("Displaying results in console:")
            try:
                print(
                    tabulate(
                        results_df, headers="keys", tablefmt="github", showindex=False
                    )
                )
            except Exception as tabulate_err:
                logger.error(
                    f"Failed to tabulate results for console output: {tabulate_err}",
                    exc_info=True,
                )
                print("\nERROR: Failed to format results for console.", file=sys.stderr)
                # Optionally print raw DataFrame as fallback
                # print("\nRaw Results DataFrame:\n", results_df)
                sys.exit(1)  # Exit with error if console output fails

        sys.exit(0)  # Successful run exit

    except QuivraError as e:  # Catch known application errors
        logger.critical(
            f"Quivra Error: {e}", exc_info=False
        )  # Typically don't need full stack for these
        print(f"\nERROR: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:  # Catch unexpected errors
        logger.critical(f"An unexpected critical error occurred: {e}", exc_info=True)
        print(f"\nCRITICAL ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
