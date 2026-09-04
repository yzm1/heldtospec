"""Streaming JSON loader using ijson for memory-efficient large file processing.

This module provides streaming JSON parsing using ijson with the yajl2_c backend
(when available) for processing large JSON files without loading them entirely
into memory.

Usage:
    This loader is automatically used for JSON files when:
    1. The `ijson` package is installed (pip install heldtospec[streaming])
    2. The file size exceeds STREAMING_THRESHOLD_BYTES (default: 100MB)
    3. OR `json_prefix` is specified in the FileSource config

The json_prefix specifies the path to array items within the JSON structure.
For example, for a file like:
    {"data": {"records": [{"id": 1}, {"id": 2}]}}

Use json_prefix="data.records.item" to stream the array elements.

Performance tips:
    - Use binary mode files (automatically handled)
    - Set use_float=True for faster number parsing
    - The yajl2_c backend is ~10x faster than pure Python
"""

from __future__ import annotations

import os
import pathlib
from importlib.util import find_spec
from typing import TYPE_CHECKING, Any, Iterator, Protocol

import polars as pl

from ..errors import DataIngestError
from ..log import logger
from ..resources import ManagedFileHandle, ManagedFsspecFile

if TYPE_CHECKING:
    from typing import Any


class _BinaryReader(Protocol):
    """The small file-like surface consumed by ijson."""

    def read(self, *args: Any, **kwargs: Any) -> Any: ...


# Default threshold: 100MB
STREAMING_THRESHOLD_BYTES = int(
    os.environ.get("HELDTOSPEC_JSON_STREAMING_THRESHOLD", str(100 * 1024 * 1024))
)

# Batch size for accumulating items before creating DataFrame
BATCH_SIZE = int(os.environ.get("HELDTOSPEC_JSON_STREAMING_BATCH_SIZE", "10000"))

# Check if ijson is available
_IJSON_AVAILABLE = False
_IJSON_BACKEND = None

try:
    import ijson

    _IJSON_AVAILABLE = True
    _IJSON_BACKEND = ijson.backend
    logger.debug(f"ijson available with backend: {_IJSON_BACKEND}")
except ImportError:
    pass


def is_streaming_available() -> bool:
    """Check if ijson streaming is available."""
    return _IJSON_AVAILABLE


def get_ijson_backend() -> str | None:
    """Get the name of the active ijson backend."""
    return _IJSON_BACKEND


def should_use_streaming(path: str, json_prefix: str | None = None) -> bool:
    """Determine if streaming should be used for a JSON file.

    Streaming is used when:
    1. ijson is installed
    2. json_prefix is explicitly specified, OR
    3. The file size exceeds STREAMING_THRESHOLD_BYTES
    """
    if not _IJSON_AVAILABLE:
        return False

    # Always stream if prefix is specified
    if json_prefix:
        return True

    # Check file size for local files
    try:
        p = pathlib.Path(path)
        if p.exists():
            return p.stat().st_size >= STREAMING_THRESHOLD_BYTES
    except Exception:
        pass

    return False


def _iter_json_items(
    file_obj: _BinaryReader,
    prefix: str,
    use_float: bool = True,
) -> Iterator[dict[str, Any]]:
    """Iterate over JSON items at the given prefix.

    Args:
        file_obj: File-like object opened in binary mode
        prefix: ijson prefix path (e.g., "data.records.item")
        use_float: Use float instead of Decimal for better performance

    Yields:
        Individual dict objects from the JSON stream
    """
    import ijson

    yield from ijson.items(file_obj, prefix, use_float=use_float)


def stream_json_to_lazyframe(
    path: str,
    json_prefix: str,
    batch_size: int | None = None,
    columns: tuple[str, ...] | None = None,
) -> pl.LazyFrame:
    """Stream a large JSON file into a Polars LazyFrame.

    This function reads a JSON file incrementally, extracting items at the
    specified prefix path and batching them into DataFrames for memory efficiency.

    Args:
        path: Path to the JSON file
        json_prefix: ijson-style prefix path to the array items.
                     Examples:
                     - "item" for top-level array [...]
                     - "data.item" for {"data": [...]}
                     - "results.records.item" for {"results": {"records": [...]}}
        batch_size: Number of items to accumulate before creating a DataFrame.
                    Defaults to BATCH_SIZE (10000).
        columns: Optional tuple of column names to select. If provided, only these
                 fields are retained from the streamed objects, reducing memory usage.

    Returns:
        A Polars LazyFrame containing all streamed items.
    """
    if not _IJSON_AVAILABLE:
        raise DataIngestError(
            "ijson is required for streaming JSON. Install with: pip install heldtospec[streaming]"
        )

    if batch_size is None:
        batch_size = BATCH_SIZE

    p = pathlib.Path(path)
    if not p.exists():
        raise FileNotFoundError(f"JSON file not found: {path}")

    logger.info(
        f"Streaming JSON file: {path} (prefix: '{json_prefix}', batch_size: {batch_size})"
    )
    if columns:
        logger.debug(f"Pruning columns: {columns}")

    logger.debug(f"Using ijson backend: {_IJSON_BACKEND}")

    frames: list[pl.LazyFrame] = []
    batch: list[dict[str, Any]] = []
    item_count = 0
    seen_keys: set[str] = set()

    try:
        with ManagedFileHandle(str(p), "rb") as f:
            for obj in _iter_json_items(f, json_prefix, use_float=True):
                if not isinstance(obj, dict):
                    # Wrap primitives or lists in a dict
                    obj = {"value": obj}

                if columns:
                    seen_keys.update(obj)
                    obj = {k: obj.get(k) for k in columns}

                batch.append(obj)
                item_count += 1

                if len(batch) >= batch_size:
                    frames.append(pl.DataFrame(batch).lazy())
                    logger.debug(
                        f"Streamed batch: {len(batch)} items (total: {item_count})"
                    )
                    batch = []

        # Handle remaining items
        if batch:
            frames.append(pl.DataFrame(batch).lazy())
            logger.debug(
                f"Streamed final batch: {len(batch)} items (total: {item_count})"
            )

    except Exception as e:
        raise DataIngestError(
            f"Error streaming JSON from {path} (prefix: '{json_prefix}'): {e}"
        ) from e

    if columns:
        never_seen = sorted(set(columns) - seen_keys)
        if never_seen and item_count:
            # The non-streaming reader does `df.select(columns)`, which raises
            # `unable to find column "extra"` for a column no record carries.
            # Pruning with `obj.get(k)` instead invented a column of nulls, so
            # the same `cols:` typo errored on a small file and silently
            # produced an all-null column on a large one - a metric on which
            # then reports 100% null rather than a mistake. Erroring is the
            # safer of the two, so streaming matches the reader it replaces.
            raise DataIngestError(
                f"Column(s) {never_seen} requested from {path} but present in "
                f"none of its {item_count} records. Found: {sorted(seen_keys)}"
            )

    if not frames:
        logger.warning(f"No items found at prefix '{json_prefix}' in {path}")
        return pl.LazyFrame()

    logger.info(f"Streamed {item_count} items from {path} in {len(frames)} batches")

    # Concatenate all frames
    if len(frames) == 1:
        return frames[0]

    # `vertical_relaxed` reconciles dtypes but requires identical column sets,
    # and each batch's schema is inferred independently from the objects in it.
    # A field that first appears after the batch boundary - BATCH_SIZE is 10000,
    # so any optional key absent from the first ten thousand records - therefore
    # blew up at concat time:
    #
    #     ComputeError: schema lengths differ  ---> FAILED HERE RESOLVING
    #     'vertical concat' <---  DF ["id", "extra"]
    #
    # The non-streaming path reads the same file without complaint, filling the
    # missing key with null, so the identical file loaded under the streaming
    # threshold and failed over it. `diagonal_relaxed` unions the columns and
    # gives exactly what `pl.read_json` gives.
    return pl.concat(frames, how="diagonal_relaxed")


def stream_json_remote(
    url: str,
    json_prefix: str,
    columns: tuple[str, ...] | None = None,
    batch_size: int | None = None,
) -> pl.LazyFrame:
    """Stream a remote JSON file into a Polars LazyFrame.

    Uses fsspec to fetch the remote file and ijson for streaming parse.

    Args:
        url: Remote URL (http://, https://, s3://, etc.)
        json_prefix: ijson-style prefix path to the array items
        columns: Optional tuple of column names to keep. If provided, dictionaries
            are pruned before DataFrame creation to save memory.
        batch_size: Number of items to accumulate before creating a DataFrame

    Returns:
        A Polars LazyFrame containing all streamed items.
    """
    if not _IJSON_AVAILABLE:
        raise DataIngestError(
            "ijson is required for streaming JSON. Install with: pip install heldtospec[streaming]"
        )

    if find_spec("fsspec") is None:
        raise DataIngestError(
            "fsspec is required for remote streaming. Install with: pip install fsspec"
        )

    if batch_size is None:
        batch_size = BATCH_SIZE

    logger.info(f"Streaming remote JSON: {url} (prefix: '{json_prefix}')")
    if columns:
        logger.debug(f"Pruning columns: {columns}")

    frames: list[pl.LazyFrame] = []
    batch: list[dict[str, Any]] = []
    item_count = 0
    seen_keys: set[str] = set()

    try:
        with ManagedFsspecFile(url, "rb") as f:
            for obj in _iter_json_items(f, json_prefix, use_float=True):
                if not isinstance(obj, dict):
                    obj = {"value": obj}

                if columns:
                    seen_keys.update(obj)
                    obj = {k: obj.get(k) for k in columns}

                batch.append(obj)
                item_count += 1

                if len(batch) >= batch_size:
                    frames.append(pl.DataFrame(batch).lazy())
                    batch = []

        if batch:
            frames.append(pl.DataFrame(batch).lazy())

    except Exception as e:
        raise DataIngestError(
            f"Error streaming remote JSON from {url} (prefix: '{json_prefix}'): {e}"
        ) from e

    if columns:
        never_seen = sorted(set(columns) - seen_keys)
        if never_seen and item_count:
            # The non-streaming reader does `df.select(columns)`, which raises
            # `unable to find column "extra"` for a column no record carries.
            # Pruning with `obj.get(k)` instead invented a column of nulls, so
            # the same `cols:` typo errored on a small file and silently
            # produced an all-null column on a large one - a metric on which
            # then reports 100% null rather than a mistake. Erroring is the
            # safer of the two, so streaming matches the reader it replaces.
            raise DataIngestError(
                f"Column(s) {never_seen} requested from {url} but present in "
                f"none of its {item_count} records. Found: {sorted(seen_keys)}"
            )

    if not frames:
        logger.warning(f"No items found at prefix '{json_prefix}' in {url}")
        return pl.LazyFrame()

    logger.info(f"Streamed {item_count} items from {url}")

    if len(frames) == 1:
        return frames[0]

    # `vertical_relaxed` reconciles dtypes but requires identical column sets,
    # and each batch's schema is inferred independently from the objects in it.
    # A field that first appears after the batch boundary - BATCH_SIZE is 10000,
    # so any optional key absent from the first ten thousand records - therefore
    # blew up at concat time:
    #
    #     ComputeError: schema lengths differ  ---> FAILED HERE RESOLVING
    #     'vertical concat' <---  DF ["id", "extra"]
    #
    # The non-streaming path reads the same file without complaint, filling the
    # missing key with null, so the identical file loaded under the streaming
    # threshold and failed over it. `diagonal_relaxed` unions the columns and
    # gives exactly what `pl.read_json` gives.
    return pl.concat(frames, how="diagonal_relaxed")


def infer_json_prefix(path: str, max_depth: int = 5) -> str | None:
    """Attempt to infer the prefix for array items in a JSON file.

    This scans the beginning of the file to find the first array and
    constructs the appropriate prefix.

    Args:
        path: Path to the JSON file
        max_depth: Maximum nesting depth to search

    Returns:
        The inferred prefix string, or None if no array found.

    Example:
        A plain block rather than a doctest: it reads a file from disk, so
        there is nothing for a doctest to run against. In this repository
        `>>>` means the example is executed and checked.

        .. code-block:: python

            infer_json_prefix("data.json")
            # -> 'results.data.item'
    """
    if not _IJSON_AVAILABLE:
        return None

    import ijson

    try:
        with ManagedFileHandle(str(path), "rb") as f:
            parser = ijson.parse(f)

            for prefix, event, _value in parser:
                if event == "map_key":
                    # Track object keys
                    pass
                elif event == "start_array":
                    # Found an array - construct the prefix
                    if prefix:
                        return f"{prefix}.item"
                    else:
                        return "item"

                # Safety limit to avoid scanning too deep
                depth = prefix.count(".") if prefix else 0
                if depth > max_depth:
                    break

    except Exception as e:
        logger.debug(f"Could not infer JSON prefix from {path}: {e}")

    return None
