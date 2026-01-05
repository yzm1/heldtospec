from functools import lru_cache

import polars as pl

from .cache import CACHE_SIZE
from .loaders import register_loader


@register_loader([".tsv", ".tab"])
@lru_cache(maxsize=CACHE_SIZE)
def read_tsv(path: str) -> pl.LazyFrame:
    """
    Reads a TSV file into a Polars LazyFrame.
    """
    return pl.scan_csv(path, separator="\t")
