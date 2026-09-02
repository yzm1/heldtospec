from functools import lru_cache

import polars as pl

from ..log import logger
from .cache import CACHE_SIZE, INFER_SCHEMA_LENGTH, SCHEMA_CACHE
from .loaders import register_loader


@register_loader([".tsv", ".tab"])
@lru_cache(maxsize=CACHE_SIZE)
def read_tsv(path: str, columns: tuple[str, ...] | None = None) -> pl.LazyFrame:
    """
    Reads a TSV file into a Polars LazyFrame.

    Schema inference depth is configurable via HELDTOSPEC_INFER_SCHEMA_LENGTH (default: 1000).
    """
    # Read back the cached schema the way `csv.py` does - `.tsv` is `scan_csv`
    # with a different separator, so it pays the same inference cost and earns
    # the same saving.
    cached_schema = SCHEMA_CACHE.get(path)
    if cached_schema:
        logger.debug("Using cached schema for %s", path)
        lf = pl.scan_csv(path, separator="\t", schema=cached_schema)
    else:
        lf = pl.scan_csv(path, separator="\t", infer_schema_length=INFER_SCHEMA_LENGTH)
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
