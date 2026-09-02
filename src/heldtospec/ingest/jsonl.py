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
    Cache size is configurable via HELDTOSPEC_FILE_CACHE_SIZE environment variable.
    """
    logger.debug("Reading JSONL: %s (cols=%s)", path_str, columns)

    # Try to load schema from cache
    cached_schema = SCHEMA_CACHE.get(path_str)

    lf = None
    if cached_schema:
        logger.debug("Using cached schema for %s", path_str)
        lf = pl.scan_ndjson(path_str, schema=cached_schema)
    else:
        lf = pl.scan_ndjson(path_str)

    # `columns` is accepted for the loader protocol but deliberately not
    # applied here. `ingest/core.py` selects the same columns immediately
    # afterwards, and it must see the file's *real* schema to do two things
    # this loader cannot: report a bad `cols:` against the full column list
    # ("Available: id, name", with a did-you-mean), and cache the schema.
    #
    # Pruning first corrupted both. The cached schema became the pruned one, and
    # `SCHEMA_CACHE` lives in ~/.cache/heldtospec/schemas and outlives the process:
    #
    #   clean cache, no cols        -> ['id', 'name']
    #   run 1: cols: [id]           -> exit 0, caches ['id']
    #   run 2: no cols, checks name -> the column is gone
    #
    # so one run with `cols:` silently narrowed every later run on that file.
    # polars pushes the projection down through the scan either way, so
    # deferring costs nothing.
    return lf
