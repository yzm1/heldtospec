import os
from functools import lru_cache
from types import ModuleType
from urllib.parse import urlparse

import polars as pl

from ..errors import DataIngestError
from .cache import CACHE_SIZE
from .loaders import register_loader

deltalake: ModuleType | None
try:
    import deltalake
except ImportError:
    deltalake = None


@register_loader([".delta"])
@lru_cache(maxsize=CACHE_SIZE)
def read_delta(path: str) -> pl.LazyFrame:
    """
    Reads a Delta Lake table into a Polars LazyFrame.

    Args:
        path: Path to the Delta table directory.
    """
    if deltalake is None:
        raise ImportError(
            "deltalake is required for Delta Lake support. Install with 'pip install heldtospec[delta]'"
        )

    # pl.scan_delta() builds a lazy plan and does not touch the filesystem
    # until collected, so a missing table would otherwise surface far from
    # here (and outside this function's try/except) on the first .collect().
    # Check eagerly so callers get a DataIngestError right away, matching the
    # other loaders (see sqlite.py, duckdb.py, json_streaming.py).
    # Local paths can be checked eagerly. Object-store URIs must be passed to
    # Polars/deltalake because ``os.path.exists("s3://...")`` is always false.
    # Their configured filesystem backend performs the authoritative remote
    # existence and credential check.
    parsed = urlparse(path)
    is_local = parsed.scheme in {"", "file"} or len(parsed.scheme) == 1
    local_path = parsed.path if parsed.scheme == "file" else path
    if is_local and not os.path.exists(local_path):
        raise DataIngestError(f"Delta table not found at path: '{path}'")

    try:
        # Polars supports scan_delta for lazy loading
        return pl.scan_delta(path)
    except Exception as e:
        raise DataIngestError(f"Error reading Delta table '{path}': {e}") from e
