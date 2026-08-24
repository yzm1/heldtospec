import os
from collections.abc import Callable
from importlib.metadata import entry_points

import polars as pl

from ..log import logger

# Cache configuration: Use environment variable or default to 32 entries
# Set to 0 to disable caching entirely
CACHE_SIZE = int(os.environ.get("QUIVRA_FILE_CACHE_SIZE", "32"))

# Loader extensions all accept a path, but format-specific options differ
# (`columns`, `xpath`, `table`, `query`, ...). The registry guarantees the
# return type; each plugin is responsible for validating its own parameters.
LoaderFn = Callable[..., pl.LazyFrame]

_LOADER_REGISTRY: dict[str, LoaderFn] = {}
_PLUGINS_LOADED = False


def register_loader(extensions: list[str]) -> Callable[[LoaderFn], LoaderFn]:
    """Decorator to register a function as a loader for specific file extensions."""

    def decorator(func: LoaderFn) -> LoaderFn:
        for ext in extensions:
            clean_ext = ext.lower()
            if not clean_ext.startswith("."):
                clean_ext = "." + clean_ext
            # Last import wins, silently. `.csv`, `.parquet`, `.pq` and `.parq`
            # were each registered twice - once by their own module and once by
            # a shadowed copy in this file - so which loader ran depended on
            # import order, and the copies that lost carried a bug the winners
            # did not (pruning columns before core reads the schema, finding
            # 375). `HookManager.register` and `ValidatorRegistry.register` both
            # announce a replacement; this one did not.
            existing = _LOADER_REGISTRY.get(clean_ext)
            if existing is not None and existing is not func:
                logger.warning(
                    "Loader for '%s' is being replaced: %s.%s -> %s.%s",
                    clean_ext,
                    existing.__module__,
                    existing.__qualname__,
                    func.__module__,
                    func.__qualname__,
                )
            _LOADER_REGISTRY[clean_ext] = func
        return func

    return decorator


def load_plugins() -> None:
    """Discover and register loaders from entry points."""
    global _PLUGINS_LOADED
    if _PLUGINS_LOADED:
        return

    # Use select() for Python 3.10+ compatibility if needed, but group= works in 3.10+
    eps = entry_points(group="quivra.loaders")
    for ep in eps:
        try:
            loader_func = ep.load()
            ext = ep.name
            if not ext.startswith("."):
                ext = "." + ext
            _LOADER_REGISTRY[ext.lower()] = loader_func
            logger.info("Registered plugin loader for '%s'", ext)
        except Exception as e:
            logger.warning("Failed to load plugin '%s': %s", ep.name, e)

    _PLUGINS_LOADED = True


def get_loader(extension: str) -> LoaderFn | None:
    """Retrieve a loader function for a given extension."""
    if not _PLUGINS_LOADED:
        load_plugins()
    return _LOADER_REGISTRY.get(extension.lower())


def list_supported_extensions() -> list[str]:
    """Every file extension quivra can load, from either mechanism.

    There are two: this loader registry, and the plugins in
    `ingest/plugins.py`. Only the registry was reported, so
    `quivra plugins list --loaders` showed 22 extensions and omitted `.json`,
    `.yaml` and `.yml` - all three of which load perfectly well:

        .json     -> loaded 3 row(s)
        .yaml     -> loaded 2 row(s)
        f.yml     -> loaded 1 row(s)

    A user checking whether quivra reads JSON was told it does not. The plugins
    now declare their extensions rather than burying them in `can_handle`, so
    this can union the two instead of guessing.
    """
    extensions = set(_LOADER_REGISTRY.keys())

    from .registry import registry

    registry.discover_plugins()
    for plugin in registry._plugins:
        extensions.update(getattr(plugin, "extensions", ()) or ())

    return sorted(extensions)


# --- Built-in Loaders ---
