import sys
from functools import lru_cache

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
            # Raise rather than return an empty frame. An empty file is a
            # data problem, and an empty frame reported it as a config one: the
            # frame has no columns, so it flowed on and failed later as
            # "Task 't' column filters resolve to no columns" - exit 1,
            # CONFIG_ERROR, blaming the user's config for an empty data file.
            # csv, parquet, json and xml all exit 2 on the same input, and the
            # two codes send different people to investigate.
            raise DataIngestError(f"TOML file '{path}' is empty.")

        # TOML root is always a dictionary (hash table)
        # We return it as a single-row DataFrame by default.
        # If the user wants to extract a list of tables, they should use 'data_path'.
        return pl.DataFrame([data]).lazy()

    except Exception as e:
        raise DataIngestError(f"Error reading TOML file '{path}': {e}") from e
