from functools import lru_cache

import polars as pl

from .cache import CACHE_SIZE
from .loaders import register_loader


@register_loader([".arrow", ".feather", ".ipc"])
@lru_cache(maxsize=CACHE_SIZE)
def read_arrow(path: str) -> pl.LazyFrame:
    """
    Reads an Arrow IPC (Feather) file into a Polars LazyFrame.
    """
    return pl.scan_ipc(path)
