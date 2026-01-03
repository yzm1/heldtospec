# src/quivra/metric_loader.py

import importlib
import pkgutil
import sys
from collections.abc import Iterable
from importlib.metadata import EntryPoint
from importlib.metadata import entry_points as importlib_entry_points
from pathlib import Path
from typing import Any, Optional

from . import registry
from .config import RootConfig
from .log import logger


def _load_metrics_from_package_or_module(
    name_to_load: str, package_path_override: Iterable[str] | None = None
) -> None:
    """
    Helper function to load metrics from a given package or module name.
    It iterates through modules in the package (if it's a package)
    and imports them, which should trigger any @register decorators.
    If it's a module, it just imports that module.
    """
    logger.debug(f"Attempting to load metrics from package/module: '{name_to_load}'")
    try:
        imported_object = importlib.import_module(name_to_load)
        logger.debug(f"Successfully imported '{name_to_load}'.")

        # Determine the path to walk for modules within the package
        path_to_walk = package_path_override
        if path_to_walk is None:  # If no override, get path from imported object
            if not hasattr(imported_object, "__path__"):
                logger.debug(
                    f"'{name_to_load}' is a module, not a package. Assuming metrics registered on its import."
                )
                return  # Nothing more to do if it's just a module
            path_to_walk = getattr(imported_object, "__path__", None)

        if not path_to_walk:
            logger.warning(
                f"Package '{name_to_load}' has no valid __path__. Cannot walk for modules."
            )
            return

        prefix = imported_object.__name__ + "."
        logger.debug(f"Walking package: {imported_object.__name__} from {path_to_walk}")
        modules_loaded_count = 0
        modules_walked = []

        for module_info in pkgutil.walk_packages(
            path=path_to_walk,  # Use the determined path
            prefix=prefix,
            onerror=lambda name_err: logger.warning(
                f"Error accessing module {name_err} in package {name_to_load}"
            ),
        ):
            modules_walked.append(module_info.name)
            if module_info.ispkg:
                logger.debug(
                    f"Skipping subpackage import during metric scan: {module_info.name}"
                )
                continue
            try:
                logger.debug(
                    f"Attempting import to register metrics from module: {module_info.name}"
                )
                if module_info.name in sys.modules:
                    logger.info(f"DEBUG: Reloading module {module_info.name}")
                    importlib.reload(sys.modules[module_info.name])
                else:
                    logger.info(f"DEBUG: Importing module {module_info.name}")
                    importlib.import_module(module_info.name)
                logger.debug(f"Successfully imported submodule: {module_info.name}")
                modules_loaded_count += 1
            except ImportError as ie:
                missing_pkg_dep = None
                if "sklearn" in str(ie).lower():
                    missing_pkg_dep = "scikit-learn (quivra[ml])"
                elif "openai" in str(ie).lower():
                    missing_pkg_dep = "openai (quivra[llm])"

                if missing_pkg_dep:
                    logger.warning(
                        f"Skipping import of '{module_info.name}': Optional dependency '{missing_pkg_dep}' likely missing."
                    )
                else:
                    logger.error(
                        f"Import error in '{module_info.name}' while scanning '{name_to_load}': {ie}",
                        exc_info=False,
                    )
            except Exception as e:
                logger.error(
                    f"Failed to import/register metrics from '{module_info.name}' while scanning '{name_to_load}': {e}",
                    exc_info=True,
                )
        logger.debug(
            f"Finished walking package '{name_to_load}'. Found modules: {modules_walked}. Imported for metrics: {modules_loaded_count}"
        )
        if modules_loaded_count == 0 and modules_walked:
            logger.debug(
                f"No metric modules were successfully imported by walking package '{name_to_load}'. Check for import errors above."
            )
        elif not modules_walked:
            logger.debug(
                f"No modules found within package '{name_to_load}' path: {path_to_walk}"
            )

    except ModuleNotFoundError:
        logger.warning(
            f"Metrics package/module '{name_to_load}' not found. Ensure it's installed and in PYTHONPATH."
        )
    except Exception as e:
        logger.error(
            f"Unexpected error loading metrics from '{name_to_load}': {e}",
            exc_info=True,
        )


def discover_and_load_all_metrics(
    current_config: RootConfig | None = None, builtin_path_override: Path | None = None
) -> None:
    """
    Dynamically loads metrics from built-in, plugin entry points,
    and optionally from config-specified packages.
    Uses builtin_path_override for testing if provided.
    """
    logger.info(
        f"Starting Quivra metric discovery and loading process... override={builtin_path_override}"
    )
    # Do NOT clear registry here - allow multiple calls to add metrics if needed,
    # rely on test fixtures to clear before tests.

    # 1. Load built-in metrics
    BUILTIN_METRICS_PACKAGE_NAME = "metrics"
    builtin_metrics_path_list: list[str] | None = None

    if builtin_path_override:
        logger.debug(
            f"Using provided built-in metrics path override: {builtin_path_override}"
        )
        # Ensure it's a list of strings for walk_packages
        builtin_metrics_path_list = [str(builtin_path_override)]
        # The fixture is responsible for ensuring the parent path is in sys.path
        # so that 'import metrics' can resolve to the dummy package.
        try:
            # Import the dummy package to ensure it's accessible via the name
            importlib.import_module(BUILTIN_METRICS_PACKAGE_NAME)
            logger.debug(
                f"Successfully imported '{BUILTIN_METRICS_PACKAGE_NAME}' using override path."
            )
        except ImportError:
            logger.error(
                f"Could not import '{BUILTIN_METRICS_PACKAGE_NAME}' even with path override. Check sys.path in test setup."
            )
            builtin_metrics_path_list = None  # Abort loading built-ins if import fails
    else:
        # Original logic to find built-ins relative to src/
        try:
            metrics_pkg = importlib.import_module(BUILTIN_METRICS_PACKAGE_NAME)
            logger.info(f"DEBUG: Loaded 'metrics' pkg: {metrics_pkg}")
            builtin_metrics_path_list = getattr(metrics_pkg, "__path__", None)
            if builtin_metrics_path_list:
                logger.info(
                    f"DEBUG: Found built-in metrics package path: {builtin_metrics_path_list}"
                )
            else:
                logger.warning(
                    f"Could not determine path for built-in metrics package '{BUILTIN_METRICS_PACKAGE_NAME}'."
                )

        except ImportError:
            logger.error(
                f"Could not import the built-in '{BUILTIN_METRICS_PACKAGE_NAME}' package. Check PYTHONPATH."
            )
            builtin_metrics_path_list = None
        except Exception as e:
            logger.error(
                f"Error locating built-in metrics from '{BUILTIN_METRICS_PACKAGE_NAME}': {e}",
                exc_info=True,
            )
            builtin_metrics_path_list = None

    # Load using the determined path (either override or discovered)
    if builtin_metrics_path_list:
        # *** FIXED: Pass the override path list to the helper function ***
        _load_metrics_from_package_or_module(
            BUILTIN_METRICS_PACKAGE_NAME, builtin_metrics_path_list
        )
    else:
        logger.warning(
            "Skipping loading of built-in metrics as path could not be determined."
        )

    # 2. Load metrics from packages specified via entry points
    logger.debug("Discovering metrics from entry points 'quivra.metrics'...")
    try:
        eps = importlib_entry_points()
        discovered_eps_group: list[Any] = []
        if hasattr(eps, "select"):
            discovered_eps_group = eps.select(group="quivra.metrics")
        elif isinstance(eps, dict) and "quivra.metrics" in eps:
            discovered_eps_group = eps.get("quivra.metrics", [])

        if discovered_eps_group:
            for entry_point in discovered_eps_group:
                ep_name = getattr(entry_point, "name", "Unknown")
                ep_value = getattr(entry_point, "value", None)
                if ep_value:
                    logger.info(
                        f"Found plugin metric entry point: '{ep_name}'. Loading from: '{ep_value}'"
                    )
                    try:
                        _load_metrics_from_package_or_module(ep_value)
                    except Exception as e:
                        logger.error(
                            f"Failed to load metrics from plugin '{ep_name}' (source: {ep_value}): {e}",
                            exc_info=True,
                        )
                else:
                    logger.warning(
                        f"Skipping entry point '{ep_name}' due to missing value."
                    )
        else:
            logger.info(
                "No external metric packages found via 'quivra.metrics' entry points."
            )
    except Exception as e:
        logger.error(f"Error discovering metrics from entry points: {e}", exc_info=True)

    # 3. (Optional) Load metrics from packages specified in config.yaml
    if current_config and current_config.metric_packages:
        logger.info(
            f"Loading metrics from packages specified in configuration: {current_config.metric_packages}"
        )
        for pkg_name_from_config in current_config.metric_packages:
            if pkg_name_from_config and isinstance(pkg_name_from_config, str):
                _load_metrics_from_package_or_module(pkg_name_from_config)
            else:
                logger.warning(
                    f"Invalid package name in 'metric_packages' config: {pkg_name_from_config}"
                )

    final_metrics_count = len(registry.get_all_metrics())
    if final_metrics_count == 0:
        logger.warning("No metrics registered after all loading attempts.")
    else:
        logger.info(
            f"Metric loading complete. Total registered metrics: {final_metrics_count}. Names: {sorted(list(registry.get_all_metrics().keys()))}"
        )
