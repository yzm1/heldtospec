import json
import pathlib
from functools import lru_cache

import polars as pl

from ..errors import DataIngestError, RemoteSourceError
from ..log import logger
from ..resources import ManagedFsspecFile
from .cache import CACHE_SIZE


@lru_cache(maxsize=CACHE_SIZE)
def _read_json_base(
    path_str: str, columns: tuple[str, ...] | None = None
) -> pl.DataFrame:
    """Reads and parses the base JSON file eagerly.

    Results are cached with LRU eviction to prevent unbounded memory growth.
    Cache size is configurable via HELDTOSPEC_FILE_CACHE_SIZE environment variable.
    """
    logger.debug(f"Reading JSON base: {path_str}")
    p = pathlib.Path(path_str)
    try:
        raw_text = p.read_text(encoding="utf-8")
        data = json.loads(raw_text)
        if isinstance(data, list) and data and not isinstance(data[0], (dict, list)):
            logger.debug(
                f"JSON at {p} is a list of primitives. Loading into 'value' column."
            )
            df = pl.DataFrame({"value": data})
        else:
            if isinstance(data, dict):
                data = [data]  # Wrap single object in list
            # Let Polars infer schema initially, data_path will handle selection/nesting
            # Handle empty list case
            if not data:
                logger.warning(
                    f"JSON file {p} loaded as empty list. Returning empty DataFrame."
                )
                return pl.DataFrame()
            df = pl.DataFrame(data)

        # `columns` is accepted for the loader protocol but deliberately not
        # applied here - the same choice `tsv.py`, `jsonl.py`, `arrow.py` and
        # `excel.py` all record. This reader was the exception, and it was the
        # exception users saw: of the ten formats, nine answered a `cols:` typo
        # with the canonical diagnostic and `.json` leaked polars' wording.
        #
        #   .csv   -> Alias 'a': requested column(s) not present in d.csv:
        #             'nmae' (did you mean 'name'?). Available: id, name
        #   .json  -> Error processing JSON file d.json: unable to find
        #             column "nmae"
        #
        # `ingest/core.py` selects the same columns immediately afterwards and
        # needs the file's real schema to name the alias, list what is
        # available and suggest the near miss. The file is already fully parsed
        # in memory by this point, so deferring the projection costs nothing.
        return df

    except json.JSONDecodeError as e:
        raise DataIngestError(f"Failed to decode JSON from {p}: {e}") from e
    except Exception as e:
        raise DataIngestError(f"Error processing JSON file {p}: {e}") from e


@lru_cache(maxsize=CACHE_SIZE)
def _read_json_remote(
    path_str: str, columns: tuple[str, ...] | None = None
) -> pl.DataFrame:
    """Reads and parses JSON from a remote path (http://, https://, s3://, etc.) eagerly.

    Uses fsspec to fetch remote files. Results are cached with LRU eviction.
    Cache size is configurable via HELDTOSPEC_FILE_CACHE_SIZE environment variable.
    """
    logger.debug(f"Reading remote JSON: {path_str}")
    # fsspec is a core dependency, but we can keep the check or rely on imports

    try:
        with ManagedFsspecFile(path_str, "r", encoding="utf-8") as f:
            raw_text = f.read()
        data = json.loads(raw_text)

        df = None
        # Same logic as _read_json_base for consistency
        if isinstance(data, list) and data and not isinstance(data[0], (dict, list)):
            logger.debug(
                f"Remote JSON at {path_str} is a list of primitives. Loading into 'value' column."
            )
            df = pl.DataFrame({"value": data})
        elif isinstance(data, dict):
            data = [data]  # Wrap single object in list
            df = pl.DataFrame(data)
        elif not data:
            logger.warning(
                f"Remote JSON file {path_str} loaded as empty list. Returning empty DataFrame."
            )
            return pl.DataFrame()
        else:
            df = pl.DataFrame(data)

        # Not applied here; see `_read_json_base` for why the projection is
        # left to `ingest/core.py`.
        return df

    except json.JSONDecodeError as e:
        raise DataIngestError(
            f"Failed to decode JSON from remote source {path_str}: {e}"
        ) from e
    except FileNotFoundError as e:
        raise RemoteSourceError(
            f"Remote JSON file not found: {path_str}. "
            "Check the URL and ensure the file exists. "
            "For S3, verify bucket permissions and credentials (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY)."
        ) from e
    except Exception as e:
        error_msg = f"Error loading remote JSON from {path_str}: {e}"
        # Provide hints based on error type
        if "timeout" in str(e).lower() or "timed out" in str(e).lower():
            error_msg += "\n\nNetwork timeout occurred. Check your connection or try again later."
        elif "401" in str(e) or "403" in str(e) or "unauthorized" in str(e).lower():
            error_msg += (
                "\n\nAuthentication error. For S3, set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY. "
                "For HTTP, ensure proper authentication headers or credentials."
            )
        elif "connection" in str(e).lower():
            error_msg += (
                "\n\nConnection failed. Check the URL and your network connection."
            )
        raise RemoteSourceError(error_msg) from e
