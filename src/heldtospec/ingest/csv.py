from functools import lru_cache

import polars as pl

from ..log import logger
from .cache import CACHE_SIZE, INFER_SCHEMA_LENGTH, SCHEMA_CACHE
from .loaders import register_loader


@register_loader([".csv"])
@lru_cache(maxsize=CACHE_SIZE)
def read_csv(path_str: str) -> pl.LazyFrame:
    """Reads a CSV file lazily using Polars scan_csv.

    Results are cached with LRU eviction to prevent unbounded memory growth.
    Cache size is configurable via HELDTOSPEC_FILE_CACHE_SIZE environment variable.
    Schema inference depth is configurable via HELDTOSPEC_INFER_SCHEMA_LENGTH (default: 1000).
    """
    logger.debug(f"Reading CSV: {path_str}")

    # Try to load schema from cache
    cached_schema = SCHEMA_CACHE.get(path_str)
    if cached_schema:
        logger.debug(f"Using cached schema for {path_str}")
        return pl.scan_csv(path_str, schema=cached_schema)

    # Use configurable infer_schema_length for better type detection
    return pl.scan_csv(
        path_str, infer_schema_length=INFER_SCHEMA_LENGTH, ignore_errors=False
    )
