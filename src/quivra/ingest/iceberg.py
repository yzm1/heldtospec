from functools import lru_cache
from types import ModuleType

import polars as pl

from ..errors import DataIngestError
from .cache import CACHE_SIZE
from .loaders import register_loader

pyiceberg: ModuleType | None
try:
    import pyiceberg
except ImportError:
    pyiceberg = None


@register_loader([".iceberg"])
@lru_cache(maxsize=CACHE_SIZE)
def read_iceberg(path: str) -> pl.LazyFrame:
    """
    Reads an Iceberg table into a Polars LazyFrame.

    Args:
        path: Path to the Iceberg table (directory or metadata file).
    """
    if pyiceberg is None:
        raise ImportError(
            "pyiceberg is required for Iceberg support. Install with 'pip install quivra[iceberg]'"
        )

    try:
        return pl.scan_iceberg(path)
    except Exception as e:
        raise DataIngestError(f"Error reading Iceberg table '{path}': {e}") from e
