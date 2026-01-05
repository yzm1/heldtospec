from functools import lru_cache

import polars as pl

from ..log import logger
from .cache import CACHE_SIZE
from .loaders import register_loader


@register_loader([".jsonl", ".ndjson"])
@lru_cache(maxsize=CACHE_SIZE)
def read_jsonl(path_str: str) -> pl.LazyFrame:
    """Reads a JSONL/NDJSON file lazily using Polars scan_ndjson.

    Results are cached with LRU eviction to prevent unbounded memory growth.
    Cache size is configurable via QUIVRA_FILE_CACHE_SIZE environment variable.
    """
    logger.debug(f"Reading JSONL: {path_str}")
    return pl.scan_ndjson(path_str)
