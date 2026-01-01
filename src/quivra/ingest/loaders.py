import functools
import os
from collections.abc import Callable
from functools import lru_cache
from typing import Dict, List, Optional

import polars as pl

from ..log import logger

# Cache configuration: Use environment variable or default to 32 entries
# Set to 0 to disable caching entirely
CACHE_SIZE = int(os.environ.get("QUIVRA_FILE_CACHE_SIZE", "32"))

# Type definition for a loader function: takes a path string, returns a LazyFrame
LoaderFn = Callable[[str], pl.LazyFrame]

_LOADER_REGISTRY: dict[str, LoaderFn] = {}


def register_loader(extensions: list[str]):
    """Decorator to register a function as a loader for specific file extensions."""

    def decorator(func: LoaderFn):
        for ext in extensions:
            clean_ext = ext.lower()
            if not clean_ext.startswith("."):
                clean_ext = "." + clean_ext
            _LOADER_REGISTRY[clean_ext] = func
        return func

    return decorator


def get_loader(extension: str) -> LoaderFn | None:
    """Retrieve a loader function for a given extension."""
    return _LOADER_REGISTRY.get(extension.lower())


def list_supported_extensions() -> list[str]:
    """List all registered file extensions."""
    return list(_LOADER_REGISTRY.keys())


# --- Built-in Loaders ---


@register_loader([".csv"])
@lru_cache(maxsize=CACHE_SIZE)
def read_csv(path_str: str) -> pl.LazyFrame:
    """Reads a CSV file lazily using Polars scan_csv.

    Results are cached with LRU eviction to prevent unbounded memory growth.
    Cache size is configurable via QUIVRA_FILE_CACHE_SIZE environment variable.
    """
    logger.debug(f"Reading CSV: {path_str}")
    # Increase infer_schema_length for better type detection
    return pl.scan_csv(path_str, infer_schema_length=1000, ignore_errors=False)


@register_loader([".parquet", ".pq", ".parq"])
@lru_cache(maxsize=CACHE_SIZE)
def read_parquet(path_str: str) -> pl.LazyFrame:
    """Reads a Parquet file lazily using Polars scan_parquet.

    Results are cached with LRU eviction to prevent unbounded memory growth.
    Cache size is configurable via QUIVRA_FILE_CACHE_SIZE environment variable.
    """
    logger.debug(f"Reading Parquet: {path_str}")
    return pl.scan_parquet(path_str)
