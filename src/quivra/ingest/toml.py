import sys
from functools import lru_cache
from typing import Any

import fsspec
import polars as pl

from ..errors import DataIngestError
from ..resources import ManagedFsspecFile
from .cache import CACHE_SIZE
from .loaders import register_loader

# Use standard library tomllib for Python 3.11+, fallback to tomli for 3.10
if sys.version_info >= (3, 11):
    import tomllib
else:
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None


@register_loader([".toml"])
@lru_cache(maxsize=CACHE_SIZE)
def read_toml(path: str) -> pl.LazyFrame:
    """
    Reads a TOML file into a Polars LazyFrame.

    Supports local and remote paths via fsspec.
    """
    if tomllib is None:
        raise ImportError(
            "TOML support requires 'tomli' for Python < 3.11. "
            "Please install it with: pip install tomli"
        )

    try:
        with ManagedFsspecFile(path, "rb") as f:
            data = tomllib.load(f)

        if not data:
            return pl.DataFrame([]).lazy()

        # TOML root is always a dictionary (hash table)
        # We return it as a single-row DataFrame by default.
        # If the user wants to extract a list of tables, they should use 'data_path'.
        return pl.DataFrame([data]).lazy()

    except Exception as e:
        raise DataIngestError(f"Error reading TOML file '{path}': {e}") from e
