import pathlib
import tempfile
import time
from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.config import FileSource
from heldtospec.ingest import load_source
from heldtospec.ingest.csv import read_csv
from heldtospec.schema_cache import SchemaCache


@pytest.fixture
def temp_cache_dir():
    with tempfile.TemporaryDirectory() as tmp:
        yield pathlib.Path(tmp)


def test_schema_cache_lifecycle(temp_cache_dir, tmp_path):
    # Create a dummy CSV
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("a,b\n1,2\n3,4")

    # Create a SchemaCache instance using temp dir
    cache = SchemaCache(cache_dir=temp_cache_dir)

    # Patch the global SCHEMA_CACHE where it is read. `loaders.py` used to hold
    # a shadowed `read_csv` that lost the registration race to `ingest/csv.py`;
    # with it removed, the CSV loader that actually runs reads SCHEMA_CACHE from
    # `ingest.csv`.
    with (
        patch("heldtospec.ingest.core.SCHEMA_CACHE", cache),
        patch("heldtospec.ingest.csv.SCHEMA_CACHE", cache),
    ):
        fs = FileSource(alias="test", path=str(csv_path))

        # 1. Load file -> Should populate cache
        load_source(fs)

        # Verify cache file exists
        cache_key = cache._generate_cache_key(csv_path)
        cache_file = temp_cache_dir / f"{cache_key}.json"
        assert cache_file.exists()

        # 2. Read CSV again -> Should use cache
        # Clear lru_cache of read_csv to force re-execution
        read_csv.cache_clear()

        with patch.object(cache, "get", wraps=cache.get) as mock_get:
            # This should call cache.get and find the schema
            read_csv(str(csv_path))
            mock_get.assert_called_with(str(csv_path))

        # 3. Modify file -> Cache should be invalid
        time.sleep(0.01)  # Ensure mtime changes
        csv_path.write_text("a,b\n1,2\n3,4\n5,6")

        # Check if get returns None due to mtime/size mismatch
        assert cache.get(str(csv_path)) is None


def test_schema_serialization(temp_cache_dir):
    cache = SchemaCache(cache_dir=temp_cache_dir)
    schema = pl.Schema({"a": pl.Int64, "b": pl.Utf8, "c": pl.Float64, "d": pl.Date})

    serialized = cache._serialize_schema(schema)
    assert serialized["a"] == "Int64"
    # Polars might return "String" or "Utf8" depending on version
    assert serialized["b"] in ["Utf8", "String"]

    deserialized = cache._deserialize_schema(serialized)
    assert deserialized == schema
