# src/heldtospec/metric_loader.py

import importlib
import inspect
import pkgutil
import sys
from collections.abc import Iterable
from pathlib import Path
from types import ModuleType

from . import registry
from .config import RootConfig
from .errors import PluginLoadError, PluginRegistrationError
from .log import logger
from .plugin_contract import DuplicatePolicy, discover_entry_points


def _has_registered_metrics(package_or_module: str) -> bool:
    """Whether the live registry contains a metric defined by this import."""
    prefix = package_or_module + "."
    return any(
        metadata.callable.__module__ == package_or_module
        or metadata.callable.__module__.startswith(prefix)
        for metadata in registry.get_all_metadata().values()
    )


def _restore_or_reload(module: ModuleType) -> None:
    restored = registry._restore_module_registrations(module)
    if restored:
        logger.debug(
            "Restored %d metric registration(s) from cached module %s",
            restored,
            module.__name__,
        )
        return
    logger.debug("Reloading cached module %s to restore its registrations", module)
    importlib.reload(module)


def _import_metric_module(
    module_name: str,
    cached_modules: set[str],
    restore_cached_registration: bool,
) -> None:
    if module_name in cached_modules and restore_cached_registration:
        _restore_or_reload(sys.modules[module_name])
    elif module_name in sys.modules:
        logger.debug("Module %s already loaded, skipping reload", module_name)
    else:
        logger.debug("Importing module %s", module_name)
        importlib.import_module(module_name)


def _optional_dependency(error: ImportError) -> str | None:
    message = str(error).lower()
    if "sklearn" in message:
        return "scikit-learn (install packages/heldtospec-ml)"
    if "openai" in message:
        return "openai (install packages/heldtospec-llm[openai])"
    return None


def _walk_metric_package(
    name: str,
    imported: ModuleType,
    path: Iterable[str],
    cached_modules: set[str],
    restore_cached_registration: bool,
    *,
    strict: bool,
) -> None:
    prefix = imported.__name__ + "."
    logger.debug("Walking package: %s from %s", imported.__name__, path)
    loaded_count = 0
    walked: list[str] = []
    for module_info in pkgutil.walk_packages(
        path=path,
        prefix=prefix,
        onerror=lambda failed: logger.warning(
            "Error accessing module %s in package %s", failed, name
        ),
    ):
        walked.append(module_info.name)
        if module_info.ispkg:
            logger.debug(
                "Skipping subpackage import during metric scan: %s", module_info.name
            )
            continue
        try:
            logger.debug(
                "Attempting import to register metrics from module: %s",
                module_info.name,
            )
            _import_metric_module(
                module_info.name, cached_modules, restore_cached_registration
            )
            logger.debug("Successfully imported submodule: %s", module_info.name)
            loaded_count += 1
        except ImportError as error:
            dependency = _optional_dependency(error)
            if dependency:
                logger.warning(
                    "Skipping import of '%s': Optional dependency '%s' likely missing.",
                    module_info.name,
                    dependency,
                )
            else:
                logger.error(
                    "Import error in '%s' while scanning '%s': %s",
                    module_info.name,
                    name,
                    error,
                    exc_info=False,
                )
            if strict:
                raise PluginLoadError(
                    f"Failed to import metric module '{module_info.name}' "
                    f"from '{name}': {error}",
                    entry_point=f"heldtospec.metrics:{name}",
                ) from error
        except Exception as error:
            logger.error(
                "Failed to import/register metrics from '%s' while scanning '%s': %s",
                module_info.name,
                name,
                error,
                exc_info=True,
            )
            if strict:
                raise PluginLoadError(
                    f"Failed to register metrics from '{module_info.name}' "
                    f"in '{name}': {error}",
                    entry_point=f"heldtospec.metrics:{name}",
                ) from error

    logger.debug(
        "Finished walking package '%s'. Found modules: %s. Imported for metrics: %s",
        name,
        walked,
        loaded_count,
    )
    if loaded_count == 0 and walked:
        logger.debug(
            "No metric modules were successfully imported by walking package '%s'.",
            name,
        )
    elif not walked:
        logger.debug("No modules found within package '%s' path: %s", name, path)


def _load_metrics_from_package_or_module(
    name_to_load: str,
    package_path_override: Iterable[str] | None = None,
    *,
    strict: bool = False,
) -> None:
    """Import a metric module or every immediate module in a metric package."""
    logger.debug("Attempting to load metrics from package/module: '%s'", name_to_load)
    try:
        cached_modules = set(sys.modules)
        restore_cached_registration = (
            name_to_load in cached_modules and not _has_registered_metrics(name_to_load)
        )
        imported_object = importlib.import_module(name_to_load)
        logger.debug("Successfully imported '%s'.", name_to_load)

        path_to_walk = package_path_override
        if path_to_walk is None:
            if not hasattr(imported_object, "__path__"):
                if restore_cached_registration and name_to_load in sys.modules:
                    _restore_or_reload(imported_object)
                logger.debug(
                    "'%s' is a module, not a package. Assuming metrics registered on its import.",
                    name_to_load,
                )
                return
            path_to_walk = getattr(imported_object, "__path__", None)

        if not path_to_walk:
            logger.warning(
                "Package '%s' has no valid __path__. Cannot walk for modules.",
                name_to_load,
            )
            return

        _walk_metric_package(
            name_to_load,
            imported_object,
            path_to_walk,
            cached_modules,
            restore_cached_registration,
            strict=strict,
        )
    except PluginLoadError:
        raise
    except ModuleNotFoundError as error:
        logger.warning(
            "Metrics package/module '%s' not found. Ensure it's installed and in PYTHONPATH.",
            name_to_load,
        )
        if strict:
            raise PluginLoadError(
                f"Metrics package/module '{name_to_load}' was not found",
                entry_point=f"heldtospec.metrics:{name_to_load}",
            ) from error
    except Exception as e:
        logger.error(
            "Unexpected error loading metrics from '%s': %s",
            name_to_load,
            e,
            exc_info=True,
        )
        if strict:
            raise PluginLoadError(
                f"Failed to load metrics from '{name_to_load}': {e}",
                entry_point=f"heldtospec.metrics:{name_to_load}",
            ) from e


def discover_and_load_all_metrics(
    current_config: RootConfig | None = None,
    builtin_path_override: Path | None = None,
    *,
    duplicate_policy: DuplicatePolicy = DuplicatePolicy.ERROR,
) -> None:
    """
    Dynamically loads metrics from built-in, plugin entry points,
    and optionally from config-specified packages.
    Uses builtin_path_override for testing if provided.
    """
    logger.info(
        "Starting HeldToSpec metric discovery and loading process... override=%s",
        builtin_path_override,
    )
    # Do NOT clear registry here - allow multiple calls to add metrics if needed,
    # rely on test fixtures to clear before tests.

    # 1. Load built-in metrics
    BUILTIN_METRICS_PACKAGE_NAME = "heldtospec.metrics"
    builtin_metrics_path_list: list[str] | None = None

    if builtin_path_override:
        logger.debug(
            "Using provided built-in metrics path override: %s", builtin_path_override
        )
        # Ensure it's a list of strings for walk_packages
        builtin_metrics_path_list = [str(builtin_path_override)]
        # The fixture is responsible for ensuring the parent path is in sys.path
        # so that 'import heldtospec.metrics' can resolve to the dummy package.
        try:
            # Import the dummy package to ensure it's accessible via the name
            importlib.import_module(BUILTIN_METRICS_PACKAGE_NAME)
            logger.debug(
                "Successfully imported '%s' using override path.",
                BUILTIN_METRICS_PACKAGE_NAME,
            )
        except ImportError:
            logger.error(
                "Could not import '%s' even with path override. Check sys.path in test setup.",
                BUILTIN_METRICS_PACKAGE_NAME,
            )
            builtin_metrics_path_list = None  # Abort loading built-ins if import fails
    else:
        # Original logic to find built-ins relative to src/
        try:
            metrics_pkg = importlib.import_module(BUILTIN_METRICS_PACKAGE_NAME)
            logger.debug("Loaded 'metrics' pkg: %s", metrics_pkg)
            builtin_metrics_path_list = getattr(metrics_pkg, "__path__", None)
            if builtin_metrics_path_list:
                logger.debug(
                    "Found built-in metrics package path: %s", builtin_metrics_path_list
                )
            else:
                logger.warning(
                    "Could not determine path for built-in metrics package '%s'.",
                    BUILTIN_METRICS_PACKAGE_NAME,
                )

        except ImportError:
            logger.error(
                "Could not import the built-in '%s' package. Check PYTHONPATH.",
                BUILTIN_METRICS_PACKAGE_NAME,
            )
            builtin_metrics_path_list = None
        except Exception as e:
            logger.error(
                "Error locating built-in metrics from '%s': %s",
                BUILTIN_METRICS_PACKAGE_NAME,
                e,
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
    logger.debug("Discovering metrics from entry points 'heldtospec.metrics'...")
    discovered = discover_entry_points(
        "heldtospec.metrics", duplicate_policy=duplicate_policy
    )
    if not discovered:
        logger.info(
            "No external metric packages found via 'heldtospec.metrics' entry points."
        )
    for plugin in discovered:
        logger.info("Loading metric plugin '%s' from %s", plugin.name, plugin.identity)
        before = registry.get_all_metadata()
        plugin.load()
        module_name = plugin.value.partition(":")[0]
        _load_metrics_from_package_or_module(module_name, strict=True)
        after = registry.get_all_metadata()
        collisions = sorted(
            name
            for name in before.keys() & after.keys()
            if _callable_origin(before[name].callable)
            != _callable_origin(after[name].callable)
        )
        if collisions and duplicate_policy == DuplicatePolicy.ERROR:
            registry._REGISTRY.clear()
            registry._REGISTRY.update(before)
            raise PluginRegistrationError(
                f"Metric plugin '{plugin.name}' replaces already registered "
                f"metric names: {collisions}",
                plugin_name=plugin.name,
                entry_point=f"{plugin.group}:{plugin.value}",
            )
        owned_names = sorted(
            name
            for name, metric_metadata in after.items()
            if _callable_origin(metric_metadata.callable)[0] == module_name
            or _callable_origin(metric_metadata.callable)[0].startswith(
                module_name + "."
            )
        )
        if not owned_names:
            raise PluginLoadError(
                f"Metric plugin '{plugin.name}' from {plugin.identity} loaded "
                "without registering any metrics",
                plugin_name=plugin.name,
                entry_point=f"{plugin.group}:{plugin.value}",
            )

    # 3. (Optional) Load metrics from packages specified in config.yaml
    if current_config and current_config.metric_packages:
        logger.info(
            "Loading metrics from packages specified in configuration: %s",
            current_config.metric_packages,
        )
        for pkg_name_from_config in current_config.metric_packages:
            if pkg_name_from_config and isinstance(pkg_name_from_config, str):
                _load_metrics_from_package_or_module(pkg_name_from_config, strict=True)
            else:
                logger.warning(
                    "Invalid package name in 'metric_packages' config: %s",
                    pkg_name_from_config,
                )

    final_metrics_count = len(registry.get_all_metrics())
    if final_metrics_count == 0:
        logger.warning("No metrics registered after all loading attempts.")
    else:
        # The count at INFO, the names at DEBUG. Listing all 86 registered
        # metric names put roughly 2KB on stderr for every run, including a
        # one-metric one -- two thirds of everything the tool printed, before
        # any result. `heldtospec plugins list` is the command for "what is
        # registered", and it answers on stdout where it can be piped.
        logger.info(
            "Metric loading complete. Total registered metrics: %s.",
            final_metrics_count,
        )
        logger.debug(
            "Registered metric names: %s",
            sorted(registry.get_all_metrics().keys()),
        )


def _callable_origin(value: object) -> tuple[str, str]:
    target = inspect.unwrap(value) if callable(value) else value
    return (
        getattr(target, "__module__", type(target).__module__),
        getattr(target, "__qualname__", type(target).__qualname__),
    )
