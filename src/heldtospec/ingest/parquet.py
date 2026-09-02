from functools import lru_cache

import polars as pl

from ..log import logger
from .cache import CACHE_SIZE
from .loaders import register_loader


@register_loader([".parquet", ".pq", ".parq"])
@lru_cache(maxsize=CACHE_SIZE)
def read_parquet(path_str: str) -> pl.LazyFrame:
    """Reads a Parquet file lazily using Polars scan_parquet.

    Results are cached with LRU eviction to prevent unbounded memory growth.
    Cache size is configurable via HELDTOSPEC_FILE_CACHE_SIZE environment variable.
    """
    logger.debug(f"Reading Parquet: {path_str}")
    return pl.scan_parquet(path_str)
