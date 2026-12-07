import hashlib
import json
import logging
import os
import pathlib
import sys
import tempfile
import time

import polars as pl

logger = logging.getLogger(__name__)

_FILE_IDENTITY_FIELDS = {
    "size": "st_size",
    "mtime_ns": "st_mtime_ns",
    "ctime_ns": "st_ctime_ns",
    "device": "st_dev",
    "inode": "st_ino",
}

# Default cache directory
CACHE_DIR = (
    pathlib.Path(os.environ.get("XDG_CACHE_HOME", pathlib.Path.home() / ".cache"))
    / "heldtospec"
    / "schemas"
)


#: Attempts at the final rename on Windows; see `_replace`.
_REPLACE_ATTEMPTS = 5


def _replace(source: pathlib.Path, target: pathlib.Path) -> None:
    """`os.replace`, retried briefly on Windows.

    Windows refuses to replace a file another handle has open, including one
    that a concurrent `os.replace` is still finishing, and says "Access is
    denied". Two tasks caching the same source at once then lost one save
    with a warning. POSIX renames do not fail that way, so there a
    PermissionError is a real permissions problem and is raised at once.
    """
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if sys.platform != "win32" or attempt == _REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(0.01 * (attempt + 1))


class SchemaCache:
    """
    Manages persistent schema caching for data files to avoid re-inference.
    """

    def __init__(self, cache_dir: pathlib.Path = CACHE_DIR):
        self.cache_dir = cache_dir
        self.enabled = os.environ.get("HELDTOSPEC_SCHEMA_CACHE", "1") == "1"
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

            stat = path.stat()
            expected_path = str(path.absolute())
            identity_matches = all(
                data.get(stored_name) == getattr(stat, stat_name)
                for stored_name, stat_name in _FILE_IDENTITY_FIELDS.items()
            )
            if data.get("file_path") != expected_path or not identity_matches:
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
                **{
                    stored_name: getattr(stat, stat_name)
                    for stored_name, stat_name in _FILE_IDENTITY_FIELDS.items()
                },
                "schema": self._serialize_schema(schema),
            }

            # A unique sibling avoids concurrent writers sharing and
            # corrupting one fixed `.json.tmp` path. The final replace is
            # atomic, so readers see either complete entry.
            tmp_file: pathlib.Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=self.cache_dir,
                    prefix=f".{cache_key}.",
                    suffix=".tmp",
                    delete=False,
                ) as stream:
                    tmp_file = pathlib.Path(stream.name)
                    json.dump(data, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                _replace(tmp_file, cache_file)
            finally:
                if tmp_file is not None:
                    tmp_file.unlink(missing_ok=True)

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
