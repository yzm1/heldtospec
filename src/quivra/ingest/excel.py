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
    Requires 'quivra[excel]' extra dependencies (fastexcel, openpyxl, or xlrd).
    """
    try:
        # read_excel is eager, so we convert to lazy immediately
        # Handling columns here would be optimization if read_excel supported it directly
        # But polars.read_excel might support it depending on engine.
        # For now, we apply selection after lazy conversion.
        lf = pl.read_excel(path).lazy()
        cols_list = list(columns) if columns else None
        if cols_list:
            return lf.select(cols_list)
        return lf
    except ImportError as e:
        raise DataIngestError(
            f"Failed to load Excel file '{path}'. "
            "Missing dependencies. Please install with 'pip install quivra[excel]'."
        ) from e
    except Exception as e:
        raise DataIngestError(f"Error reading Excel file '{path}': {e}") from e
