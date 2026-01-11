from functools import lru_cache

import polars as pl

from ..log import logger
from ..schema_cache import SCHEMA_CACHE
from .cache import CACHE_SIZE
from .loaders import register_loader


@register_loader([".jsonl", ".ndjson"])
@lru_cache(maxsize=CACHE_SIZE)
def read_jsonl(path_str: str, columns: tuple[str, ...] | None = None) -> pl.LazyFrame:
    """Reads a JSONL/NDJSON file lazily using Polars scan_ndjson.

    Results are cached with LRU eviction to prevent unbounded memory growth.
    Cache size is configurable via QUIVRA_FILE_CACHE_SIZE environment variable.
    """
    logger.debug("Reading JSONL: %s (cols=%s)", path_str, columns)
    cols_list = list(columns) if columns else None

    # Try to load schema from cache
    cached_schema = SCHEMA_CACHE.get(path_str)

    lf = None
    if cached_schema:
        logger.debug("Using cached schema for %s", path_str)
        lf = pl.scan_ndjson(path_str, schema=cached_schema)
    else:
        lf = pl.scan_ndjson(path_str)

    if cols_list:
        return lf.select(cols_list)
    return lf
