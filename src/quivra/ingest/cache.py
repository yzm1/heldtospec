import os
import sys
from functools import lru_cache
from typing import Any, cast

from ..log import logger
from ..schema_cache import SCHEMA_CACHE, SchemaCache

__all__ = [
    "SCHEMA_CACHE",
    "SchemaCache",
    "clear_file_cache",
    "CACHE_SIZE",
    "INFER_SCHEMA_LENGTH",
]

# Cache configuration: Use environment variable or default to 32 entries
# Set to 0 to disable caching entirely
CACHE_SIZE = int(os.environ.get("QUIVRA_FILE_CACHE_SIZE", "32"))

# Schema inference length: how many rows to sample for type inference
# Higher values improve accuracy but slow down initial scan
# Default is 1000 rows which balances accuracy and performance
INFER_SCHEMA_LENGTH = int(os.environ.get("QUIVRA_INFER_SCHEMA_LENGTH", "1000"))


def clear_file_cache() -> None:
    """Clear all file loading caches.

    This is useful in long-running processes or when you need to force
    reloading of files that may have changed on disk. Clears the LRU caches
    for _read_csv, _read_json_base, and _read_parquet.

    Example:
        >>> from quivra.ingest import clear_file_cache
        >>> clear_file_cache()  # Force reload on next file access
    """
    from .json import _read_json_base, _read_json_remote
    from .loaders import read_csv, read_parquet

    cast(Any, read_csv).cache_clear()
    cast(Any, read_parquet).cache_clear()
    cast(Any, _read_json_base).cache_clear()
    cast(Any, _read_json_remote).cache_clear()
    logger.debug("File caches cleared.")
