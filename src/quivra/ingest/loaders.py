import functools
import os
import sys
from collections.abc import Callable
from functools import lru_cache
from importlib.metadata import entry_points
from typing import Any, Dict, List, Optional

import polars as pl

from ..log import logger
from ..schema_cache import SCHEMA_CACHE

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


@register_loader([".csv"])
@lru_cache(maxsize=CACHE_SIZE)
def read_csv(path_str: str, columns: tuple[str, ...] | None = None) -> pl.LazyFrame:
    """Reads a CSV file lazily using Polars scan_csv."""
    logger.debug("Reading CSV: %s (cols=%s)", path_str, columns)

    # Polars expects list or None
    cols_list = list(columns) if columns else None

    # Try to load schema from cache
    cached_schema = SCHEMA_CACHE.get(path_str)
    if cached_schema:
        # If we have cached schema, we can still use it.
        # But if columns are provided, we should check if they exist in schema?
        # Polars scan_csv handles columns projection.
        logger.debug("Using cached schema for %s", path_str)
        # Note: scan_csv with schema ignores infer_schema_length
        return (
            pl.scan_csv(path_str, schema=cached_schema).select(cols_list)
            if cols_list
            else pl.scan_csv(path_str, schema=cached_schema)
        )

    # Increase infer_schema_length for better type detection
    # If columns projection happens here, it saves parsing unused columns?
    # scan_csv doesn't have a 'columns' argument in older versions? It should have.
    # Actually pl.scan_csv(..., with_column_names=...)
    # No, it's usually `select` after scan for CSV unless using `csv` reader directly.
    # Ah, Polars `scan_csv` DOES NOT have `columns` parameter in some versions?
    # Let me check current Polars environment. It generally supports projection pushdown.
    # But passing it explicitly might be needed for optimization depending on version.
    # Actually, `pl.scan_csv` usually handles it via optimizer.
    # But `read_csv` (eager) has `columns`.
    # `scan_csv` relies on query optimizer.
    # SO: Doing `pl.scan_csv(...).select(...)` is sufficient for Polars to optimize.
    # BUT, if I put `select` inside the cached function, I get different cache entries for different columns.
    # This is GOOD. We want to cache the plan for specific columns if we call it often.

    lf = pl.scan_csv(path_str, infer_schema_length=1000, ignore_errors=False)
    if cols_list:
        return lf.select(cols_list)
    return lf


@register_loader([".parquet", ".pq", ".parq"])
@lru_cache(maxsize=CACHE_SIZE)
def read_parquet(path_str: str, columns: tuple[str, ...] | None = None) -> pl.LazyFrame:
    """Reads a Parquet file lazily using Polars scan_parquet."""
    logger.debug("Reading Parquet: %s (cols=%s)", path_str, columns)
    cols_list = list(columns) if columns else None

    # scan_parquet might optimize strictly better if we don't pass columns but select after?
    # Or cleaner to just select.
    lf = pl.scan_parquet(path_str)
    if cols_list:
        return lf.select(cols_list)
    return lf
