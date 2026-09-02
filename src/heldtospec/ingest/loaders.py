import os
from collections.abc import Callable

import polars as pl

from ..errors import PluginLoadError, PluginRegistrationError
from ..log import logger
from ..plugin_contract import DuplicatePolicy, discover_entry_points

# Cache configuration: Use environment variable or default to 32 entries
# Set to 0 to disable caching entirely
CACHE_SIZE = int(os.environ.get("HELDTOSPEC_FILE_CACHE_SIZE", "32"))

# Loader extensions all accept a path, but format-specific options differ
# (`columns`, `xpath`, `table`, `query`, ...). The registry guarantees the
# return type; each plugin is responsible for validating its own parameters.
LoaderFn = Callable[..., pl.LazyFrame]

_LOADER_REGISTRY: dict[str, LoaderFn] = {}
_PLUGINS_LOADED = False


def register_loader(
    extensions: list[str], *, override: bool = False
) -> Callable[[LoaderFn], LoaderFn]:
    """Decorator to register a function as a loader for specific file extensions."""

    def decorator(func: LoaderFn) -> LoaderFn:
        for ext in extensions:
            clean_ext = ext.lower()
            if not clean_ext.startswith("."):
                clean_ext = "." + clean_ext
            # Re-importing the same callable is idempotent. A different claimant
            # is a configuration error unless replacement is explicitly enabled.
            existing = _LOADER_REGISTRY.get(clean_ext)
            if existing is not None and existing is not func:
                if not override:
                    raise PluginRegistrationError(
                        f"Loader name '{clean_ext}' is already registered by "
                        f"{existing.__module__}.{existing.__qualname__}; pass "
                        "override=True to replace it explicitly",
                        plugin_name=clean_ext,
                        entry_point="heldtospec.loaders",
                    )
                logger.warning(
                    "Explicitly replacing loader for '%s': %s.%s -> %s.%s",
                    clean_ext,
                    existing.__module__,
                    existing.__qualname__,
                    func.__module__,
                    func.__qualname__,
                )
            _LOADER_REGISTRY[clean_ext] = func
        return func

    return decorator


def load_plugins(
    duplicate_policy: DuplicatePolicy = DuplicatePolicy.ERROR,
) -> None:
    """Discover and register loaders from entry points."""
    global _PLUGINS_LOADED
    if _PLUGINS_LOADED:
        return

    for plugin in discover_entry_points(
        "heldtospec.loaders", duplicate_policy=duplicate_policy
    ):
        loader_func = plugin.load()
        if not callable(loader_func):
            raise PluginLoadError(
                f"Loader plugin '{plugin.name}' from {plugin.identity} must be callable",
                plugin_name=plugin.name,
                entry_point=f"{plugin.group}:{plugin.value}",
            )
        register_loader(
            [plugin.name],
            override=duplicate_policy == DuplicatePolicy.REPLACE,
        )(loader_func)
        logger.info(
            "Registered loader plugin '%s' from %s", plugin.name, plugin.identity
        )

    _PLUGINS_LOADED = True


def get_loader(extension: str) -> LoaderFn | None:
    """Retrieve a loader function for a given extension."""
    if not _PLUGINS_LOADED:
        load_plugins()
    return _LOADER_REGISTRY.get(extension.lower())


def list_supported_extensions() -> list[str]:
    """Every file extension heldtospec can load, from either mechanism.

    There are two sources of support: this loader registry and the data-source
    plugins in ``ingest/plugins.py``. Data-source plugins declare their file
    extensions, so callers receive the deterministic union of both registries.

    Both are asked to discover first. This read the registry dict directly and
    discovered only the data-source side, so an extension registered through a
    ``heldtospec.loaders`` entry point was missing until something else happened to
    call ``get_loader`` - which does discover - earlier in the process::

        before any loader lookup: '.xyz' listed: False
        get_loader('.xyz') resolves: True
        after the lookup:  '.xyz' listed: True

    So the answer depended on call order, and `heldtospec plugins list` told a
    plugin author their loader had not registered when it had. Discovery is
    guarded by ``_PLUGINS_LOADED``, so asking again costs nothing.
    """
    load_plugins()
    extensions = set(_LOADER_REGISTRY.keys())

    from .registry import registry

    registry.discover_plugins()
    for plugin in registry._plugins:
        extensions.update(getattr(plugin, "extensions", ()) or ())

    return sorted(extensions)


# --- Built-in Loaders ---
