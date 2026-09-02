from functools import lru_cache

import polars as pl

from .cache import CACHE_SIZE
from .loaders import register_loader


@register_loader([".arrow", ".feather", ".ipc"])
@lru_cache(maxsize=CACHE_SIZE)
def read_arrow(path: str, columns: tuple[str, ...] | None = None) -> pl.LazyFrame:
    """
    Reads an Arrow IPC (Feather) file into a Polars LazyFrame.
    """
    # Keep the complete source schema here. ``ingest/core.py`` validates and
    # applies ``columns`` after loading, which gives users the canonical alias,
    # path, available-column, and did-you-mean diagnostics for a bad request.
    return pl.scan_ipc(path)
