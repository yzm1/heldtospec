import os
import re
from functools import lru_cache
from types import ModuleType
from urllib.parse import ParseResult, unquote, urlparse
from urllib.request import url2pathname

import polars as pl

from ..errors import DataIngestError
from .cache import CACHE_SIZE
from .loaders import register_loader

pyiceberg: ModuleType | None
try:
    import pyiceberg
except ImportError:
    pyiceberg = None


def _local_path(parsed: ParseResult) -> str:
    """The filesystem path a `file:` URI names, in either form Windows meets.

    `file:///C:/data/t` has the path `/C:/data/t`, which does not exist on
    Windows, so `url2pathname` is needed. pyiceberg on Windows writes
    `file://C:\\data/t` instead, which puts the drive where a URI's host
    goes; there the path is the host and the path joined.
    """
    if re.match(r"[A-Za-z]:", parsed.netloc):
        return parsed.netloc + unquote(parsed.path)
    return url2pathname(parsed.path)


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
            "pyiceberg is required for Iceberg support. Install with 'pip install heldtospec[iceberg]'"
        )

    # `pl.scan_iceberg()` builds a lazy plan and does not touch the filesystem
    # until collected, so a missing table surfaces far from here and outside
    # this function's try/except:
    #
    #   pl.scan_iceberg("/nonexistent/table")  -> LazyFrame, no error
    #   .collect()                             -> FileNotFoundError: Failed to
    #                                             open local file '.../metadata/...'
    #
    # `delta.py` already checks eagerly for exactly this reason, and its comment
    # names the same sibling loaders (sqlite.py, duckdb.py, json_streaming.py).
    # Local paths can be checked here; object-store URIs must be left to the
    # configured filesystem backend, because `os.path.exists("s3://...")` is
    # always false.
    parsed = urlparse(path)
    is_local = parsed.scheme in {"", "file"} or len(parsed.scheme) == 1
    local_path = _local_path(parsed) if parsed.scheme == "file" else path
    if is_local and not os.path.exists(local_path):
        raise DataIngestError(f"Iceberg table not found at path: '{path}'")

    try:
        return pl.scan_iceberg(path)
    except Exception as e:
        raise DataIngestError(f"Error reading Iceberg table '{path}': {e}") from e
