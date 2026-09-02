import os

from ..log import logger
from ..schema_cache import SCHEMA_CACHE, SchemaCache

__all__ = [
    "SCHEMA_CACHE",
    "is_caching_disabled",
    "set_caching_disabled",
    "SchemaCache",
    "clear_file_cache",
    "CACHE_SIZE",
    "SCHEMA_CACHED_EXTENSIONS",
    "INFER_SCHEMA_LENGTH",
]

# Cache configuration: Use environment variable or default to 32 entries
# Set to 0 to disable caching entirely
CACHE_SIZE = int(os.environ.get("HELDTOSPEC_FILE_CACHE_SIZE", "32"))

#: The formats whose schema is worth caching: the delimited and line-delimited
#: text formats, where polars samples rows to infer types. A binary format
#: carries its schema in the file, so caching it saves nothing.
#:
#: Kept here rather than in `ingest/core.py` because the writer and the readers
#: have to agree, and they did not: core saved for `.csv`, `.jsonl` and
#: `.ndjson`, `csv.py` and `jsonl.py` read it back, and `.tsv`/`.tab` - which is
#: `scan_csv` with a tab separator, the same inference cost as `.csv` - was in
#: neither, while carrying a copied comment about the cache it never touched.
#: Re-reading a wide file measured:
#:
#:   wide.csv  first 26.7 ms, again 3.0 ms   (schema cached)
#:   wide.tsv  first  7.1 ms, again 7.0 ms   (never cached)
SCHEMA_CACHED_EXTENSIONS = frozenset({".csv", ".tsv", ".tab", ".jsonl", ".ndjson"})

# Schema inference length: how many rows to sample for type inference
# Higher values improve accuracy but slow down initial scan
# Default is 1000 rows which balances accuracy and performance
INFER_SCHEMA_LENGTH = int(os.environ.get("HELDTOSPEC_INFER_SCHEMA_LENGTH", "1000"))


#: Set by `--no-cache`. Checked at load time rather than baked into the
#: decorators, because `HELDTOSPEC_FILE_CACHE_SIZE` is read once at import and the
#: `@lru_cache` decorators consume it immediately - so setting the environment
#: variable from `cli/main.py`, which runs long after those imports, changed
#: nothing at all while logging "File caching disabled (--no-cache)".
_CACHING_DISABLED = False


def set_caching_disabled(disabled: bool) -> None:
    """Turn file caching off (or on) for the rest of the process."""
    global _CACHING_DISABLED
    _CACHING_DISABLED = disabled


def is_caching_disabled() -> bool:
    return _CACHING_DISABLED


def clear_file_cache() -> None:
    """Clear every file-loading cache in `heldtospec.ingest`.

    This used to name four functions - `read_csv`, `read_parquet`,
    `_read_json_base`, `_read_json_remote` - while fifteen modules under
    `ingest/` decorate a loader with `@lru_cache`. So a documented "clear all"
    left most of them populated, and a file that had changed on disk still
    loaded its old contents:

        .toml   1 row -> file grown to 2 -> after clear_file_cache(): 1 (STALE)
        .xml    1 row -> file grown to 2 -> after clear_file_cache(): 1 (STALE)
        .jsonl  1 row -> file grown to 2 -> after clear_file_cache(): 2 (fresh)
        .csv    1 row -> file grown to 2 -> after clear_file_cache(): 2 (fresh)

    Discovering the caches rather than listing them means a new loader is
    covered the moment it is written - the list cannot drift, because there
    is no list.
    """
    import importlib
    import pkgutil

    import heldtospec.ingest as ingest_package

    cleared = 0
    for module_info in pkgutil.iter_modules(ingest_package.__path__):
        try:
            module = importlib.import_module(
                f"{ingest_package.__name__}.{module_info.name}"
            )
        except Exception as exc:  # pragma: no cover - optional extras
            logger.debug("Skipping %s while clearing caches: %s", module_info.name, exc)
            continue
        for attribute in vars(module).values():
            clearer = getattr(attribute, "cache_clear", None)
            if callable(clearer):
                clearer()
                cleared += 1

    logger.debug("File caches cleared (%d cached loaders).", cleared)
