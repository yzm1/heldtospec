import functools
import os
import sys
from collections.abc import Callable
from functools import lru_cache
from importlib.metadata import entry_points
from typing import Dict, List, Optional

import polars as pl

from ..log import logger
from ..schema_cache import SCHEMA_CACHE

# Cache configuration: Use environment variable or default to 32 entries
# Set to 0 to disable caching entirely
CACHE_SIZE = int(os.environ.get("QUIVRA_FILE_CACHE_SIZE", "32"))

# Type definition for a loader function: takes a path string, returns a LazyFrame
LoaderFn = Callable[[str], pl.LazyFrame]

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
    """List all registered file extensions."""
    return list(_LOADER_REGISTRY.keys())


# --- Built-in Loaders ---


@register_loader([".csv"])
@lru_cache(maxsize=CACHE_SIZE)
def read_csv(path_str: str) -> pl.LazyFrame:
    """Reads a CSV file lazily using Polars scan_csv."""
    logger.debug("Reading CSV: %s", path_str)

    # Try to load schema from cache
    cached_schema = SCHEMA_CACHE.get(path_str)
    if cached_schema:
        logger.debug("Using cached schema for %s", path_str)
        return pl.scan_csv(path_str, schema=cached_schema)

    # Increase infer_schema_length for better type detection
    return pl.scan_csv(path_str, infer_schema_length=1000, ignore_errors=False)


@register_loader([".parquet", ".pq", ".parq"])
@lru_cache(maxsize=CACHE_SIZE)
def read_parquet(path_str: str) -> pl.LazyFrame:
    """Reads a Parquet file lazily using Polars scan_parquet."""
    logger.debug("Reading Parquet: %s", path_str)
    return pl.scan_parquet(path_str)
