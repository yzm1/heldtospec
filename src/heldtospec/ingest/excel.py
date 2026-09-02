from functools import lru_cache

import polars as pl

from ..errors import DataIngestError
from .cache import CACHE_SIZE
from .loaders import register_loader


@register_loader([".xlsx", ".xls"])
@lru_cache(maxsize=CACHE_SIZE)
def read_excel(path: str, columns: tuple[str, ...] | None = None) -> pl.LazyFrame:
    """
    Reads an Excel file into a Polars LazyFrame.

    Note: This reads the first sheet by default.
    Requires 'heldtospec[excel]' extra dependencies (fastexcel, openpyxl, or xlrd).
    """
    try:
        # Keep the complete source schema here. ``ingest/core.py`` validates
        # and applies ``columns`` after loading, which gives users the canonical
        # alias, path, available-column, and did-you-mean diagnostics for a bad
        # request.
        return pl.read_excel(path).lazy()
    except ImportError as e:
        raise DataIngestError(
            f"Failed to load Excel file '{path}'. "
            "Missing dependencies. Please install with 'pip install heldtospec[excel]'."
        ) from e
    except Exception as e:
        raise DataIngestError(f"Error reading Excel file '{path}': {e}") from e
