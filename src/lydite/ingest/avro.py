from functools import lru_cache

import polars as pl

from ..errors import DataIngestError
from .cache import CACHE_SIZE
from .loaders import register_loader


@register_loader([".avro"])
@lru_cache(maxsize=CACHE_SIZE)
def read_avro(path: str) -> pl.LazyFrame:
    """
    Reads an Avro file into a Polars LazyFrame.

    Args:
        path: Path to the Avro file.
    """
    try:
        # Polars read_avro reads eagerly, so we convert to lazy immediately.
        # Note: Polars does not currently support scan_avro for lazy loading from disk.
        return pl.read_avro(path).lazy()
    except Exception as e:
        raise DataIngestError(f"Error reading Avro file '{path}': {e}") from e
