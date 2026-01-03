from functools import lru_cache

import polars as pl

from ..log import logger
from .cache import CACHE_SIZE, SCHEMA_CACHE
from .loaders import register_loader


@register_loader([".csv"])
@lru_cache(maxsize=CACHE_SIZE)
def read_csv(path_str: str) -> pl.LazyFrame:
    """Reads a CSV file lazily using Polars scan_csv.

    Results are cached with LRU eviction to prevent unbounded memory growth.
    Cache size is configurable via QUIVRA_FILE_CACHE_SIZE environment variable.
    """
    logger.debug(f"Reading CSV: {path_str}")

    # Try to load schema from cache
    cached_schema = SCHEMA_CACHE.get(path_str)
    if cached_schema:
        logger.debug(f"Using cached schema for {path_str}")
        return pl.scan_csv(path_str, schema=cached_schema)

    # Increase infer_schema_length for better type detection if needed
    # ignore_errors=True can hide issues, consider removing or making configurable
    return pl.scan_csv(path_str, infer_schema_length=1000, ignore_errors=False)
