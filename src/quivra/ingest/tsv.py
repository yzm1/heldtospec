from functools import lru_cache

import polars as pl

from .cache import CACHE_SIZE, INFER_SCHEMA_LENGTH
from .loaders import register_loader


@register_loader([".tsv", ".tab"])
@lru_cache(maxsize=CACHE_SIZE)
def read_tsv(path: str, columns: tuple[str, ...] | None = None) -> pl.LazyFrame:
    """
    Reads a TSV file into a Polars LazyFrame.

    Schema inference depth is configurable via QUIVRA_INFER_SCHEMA_LENGTH (default: 1000).
    """
    cols_list = list(columns) if columns else None
    lf = pl.scan_csv(path, separator="\t", infer_schema_length=INFER_SCHEMA_LENGTH)
    if cols_list:
        return lf.select(cols_list)
    return lf
