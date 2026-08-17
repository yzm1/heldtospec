import hashlib
import json
import logging
import os
import pathlib
from typing import Any, Dict, Optional

import polars as pl

logger = logging.getLogger(__name__)

# Default cache directory
CACHE_DIR = (
    pathlib.Path(os.environ.get("XDG_CACHE_HOME", pathlib.Path.home() / ".cache"))
    / "quivra"
    / "schemas"
)


class SchemaCache:
    """
    Manages persistent schema caching for data files to avoid re-inference.
    """

    def __init__(self, cache_dir: pathlib.Path = CACHE_DIR):
        self.cache_dir = cache_dir
        self.enabled = os.environ.get("QUIVRA_SCHEMA_CACHE", "1") == "1"
        if self.enabled:
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                logger.warning(
                    "Failed to create schema cache directory: %s. Caching disabled.", e
                )
                self.enabled = False

    def get(self, file_path: str | pathlib.Path) -> pl.Schema | None:
        """
        Retrieve cached schema for a file if it exists and is valid.
        """
        if not self.enabled:
            return None

        path = pathlib.Path(file_path)
        if not path.exists():
            return None

        cache_key = self._generate_cache_key(path)
        cache_file = self.cache_dir / f"{cache_key}.json"

        if not cache_file.exists():
            return None

        try:
            with open(cache_file) as f:
                data = json.load(f)

            # Verify metadata matches to ensure the file hasn't changed.
            # st_mtime_ns is an exact integer at nanosecond resolution;
            # st_mtime is a float in seconds, so on filesystems with coarse
            # mtime granularity a same-size rewrite within one tick compared
            # equal and a stale schema was served. Entries written before this
            # key existed have no "mtime_ns" and are simply treated as stale.
            stat = path.stat()
            if (
                data.get("size") != stat.st_size
                or data.get("mtime_ns") != stat.st_mtime_ns
            ):
                logger.debug("Cache invalid for %s (file changed).", path)
                return None

            return self._deserialize_schema(data["schema"])
        except Exception as e:
            logger.warning("Failed to read schema cache for %s: %s", path, e)
            return None

    def save(self, file_path: str | pathlib.Path, schema: pl.Schema) -> None:
        """
        Save schema to cache.
        """
        if not self.enabled:
            return

        path = pathlib.Path(file_path)
        if not path.exists():
            return

        try:
            cache_key = self._generate_cache_key(path)
            cache_file = self.cache_dir / f"{cache_key}.json"

            stat = path.stat()
            data = {
                "file_path": str(path.absolute()),
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
                "schema": self._serialize_schema(schema),
            }

            # Write via a temp file and atomic replace: a truncated cache file
            # from an interrupted write would otherwise have to be caught and
            # discarded on every later read.
            tmp_file = cache_file.with_suffix(".json.tmp")
            with open(tmp_file, "w") as f:
                json.dump(data, f)
            tmp_file.replace(cache_file)

            logger.debug("Saved schema cache for %s", path)
        except Exception as e:
            logger.warning("Failed to save schema cache for %s: %s", path, e)

    def _generate_cache_key(self, path: pathlib.Path) -> str:
        """Generate a unique hash for the file path."""
        # We use the absolute path string as the key source.
        # The validity is checked via mtime/size in the content.
        path_str = str(path.absolute())
        # usedforsecurity=False: this is a cache key, not a security digest.
        # A bare hashlib.md5() raises ValueError on a FIPS-enabled
        # interpreter, which would break schema caching outright there.
        return hashlib.md5(path_str.encode("utf-8"), usedforsecurity=False).hexdigest()

    def _serialize_schema(self, schema: pl.Schema) -> dict[str, str]:
        """Convert Polars Schema to a JSON-serializable dictionary."""
        # We use the string representation of the dtype
        return {name: str(dtype) for name, dtype in schema.items()}

    def _deserialize_schema(self, schema_dict: dict[str, str]) -> pl.Schema | None:
        """Convert dictionary back to Polars Schema."""
        schema_fields = {}
        for name, type_str in schema_dict.items():
            dtype = self._parse_dtype(type_str)
            if dtype is None:
                logger.debug(
                    "Could not deserialize type '%s' for column '%s'.", type_str, name
                )
                return None  # Fail safe if we can't reconstruct the full schema
            schema_fields[name] = dtype
        return pl.Schema(schema_fields)

    def _parse_dtype(self, type_str: str) -> pl.DataType | None:
        """Parse a string representation of a Polars DataType."""
        # Handle simple types
        simple_types = {
            "Int8": pl.Int8(),
            "Int16": pl.Int16(),
            "Int32": pl.Int32(),
            "Int64": pl.Int64(),
            "UInt8": pl.UInt8(),
            "UInt16": pl.UInt16(),
            "UInt32": pl.UInt32(),
            "UInt64": pl.UInt64(),
            "Float32": pl.Float32(),
            "Float64": pl.Float64(),
            "String": pl.String(),
            "Utf8": pl.Utf8(),
            "Boolean": pl.Boolean(),
            "Date": pl.Date(),
            "Datetime": pl.Datetime(),
            "Time": pl.Time(),
            "Duration": pl.Duration(),
            "Binary": pl.Binary(),
            "Null": pl.Null(),
            "Unknown": pl.Unknown(),
            "Object": pl.Object(),
        }

        if type_str in simple_types:
            return simple_types[type_str]

        # Handle parameterized types (e.g., Datetime(time_unit='us', time_zone=None))
        # This is a simple parser and might not cover all cases.
        # For now, we fallback to None for complex types to force re-inference.

        # Try to match simple types ignoring parameters if safe?
        # e.g. "Datetime(tu='us', tz=None)" -> pl.Datetime
        # But we need the exact parameters for correct schema.

        # For now, let's try to eval it safely-ish or just support common ones.
        # Since we only support CSVs mostly, types are usually simple.

        return None


# Global instance
SCHEMA_CACHE = SchemaCache()
