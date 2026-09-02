"""The schema cache's writer and its readers have to name the same formats.

`ingest/core.py` saved a schema for a hardcoded `[".csv", ".jsonl", ".ndjson"]`
while `csv.py` and `jsonl.py` read one back. `.tsv`/`.tab` - `scan_csv` with a
tab separator, so the same row-sampling inference cost as `.csv` - appeared in
neither, and re-inferred on every load forever:

    wide.csv  first 26.7 ms, again 3.0 ms   (schema cached)
    wide.tsv  first  7.1 ms, again 7.0 ms   (never cached)

One list now, in `ingest/cache.py`, so the two sides cannot drift apart again.
"""

import polars as pl
import pytest

from heldtospec.config import FileSource
from heldtospec.ingest import clear_file_cache, load_source
from heldtospec.ingest.cache import SCHEMA_CACHED_EXTENSIONS
from heldtospec.schema_cache import SCHEMA_CACHE

FRAME = pl.DataFrame({"id": [1, 2, 3], "name": ["a", "b", "c"], "qty": [7, 8, 9]})

WRITERS = {
    ".csv": lambda p: FRAME.write_csv(p),
    ".tsv": lambda p: FRAME.write_csv(p, separator="\t"),
    ".tab": lambda p: FRAME.write_csv(p, separator="\t"),
    ".jsonl": lambda p: FRAME.write_ndjson(p),
    ".ndjson": lambda p: FRAME.write_ndjson(p),
}


@pytest.fixture
def private_cache(tmp_path, monkeypatch):
    """Never touch the developer's real ~/.cache/heldtospec/schemas."""
    monkeypatch.setattr(SCHEMA_CACHE, "cache_dir", tmp_path / "schemas")
    SCHEMA_CACHE.cache_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(SCHEMA_CACHE, "enabled", True)
    clear_file_cache()
    yield
    clear_file_cache()


def test_the_declared_set_is_exactly_the_text_formats():
    assert set(WRITERS) == SCHEMA_CACHED_EXTENSIONS


@pytest.mark.parametrize("suffix", sorted(WRITERS))
def test_every_declared_format_actually_gets_cached(suffix, tmp_path, private_cache):
    path = tmp_path / f"d{suffix}"
    WRITERS[suffix](path)

    assert SCHEMA_CACHE.get(str(path)) is None
    load_source(FileSource(alias="a", path=str(path))).collect_schema()

    cached = SCHEMA_CACHE.get(str(path))
    assert cached is not None, f"{suffix} declares caching but nothing was stored"
    assert list(cached.names()) == ["id", "name", "qty"]


def test_a_binary_format_is_not_cached(tmp_path, private_cache):
    """Guard: the sweep above must not pass by caching everything.

    A parquet file carries its own schema, so caching it would buy nothing.
    """
    path = tmp_path / "d.parquet"
    FRAME.write_parquet(path)
    load_source(FileSource(alias="a", path=str(path))).collect_schema()

    assert SCHEMA_CACHE.get(str(path)) is None


@pytest.mark.parametrize("suffix", sorted(WRITERS))
def test_reading_through_the_cache_returns_the_same_data(
    suffix, tmp_path, private_cache
):
    path = tmp_path / f"d{suffix}"
    WRITERS[suffix](path)

    first = load_source(FileSource(alias="a", path=str(path))).collect()
    clear_file_cache()  # force the second load to go through the stored schema
    second = load_source(FileSource(alias="a", path=str(path))).collect()

    assert second.schema == first.schema
    assert second.to_dicts() == first.to_dicts()


@pytest.mark.parametrize("suffix", sorted(WRITERS))
def test_a_narrowed_run_does_not_narrow_the_next_one(suffix, tmp_path, private_cache):
    """The poisoning `tsv.py` and `jsonl.py` both warn about, now that `.tsv`
    writes to this cache too: one run with `cols:` must not hide columns from
    every later run on the same file.
    """
    path = tmp_path / f"d{suffix}"
    WRITERS[suffix](path)

    load_source(FileSource(alias="a", path=str(path), cols=["id"])).collect()
    clear_file_cache()
    full = load_source(FileSource(alias="a", path=str(path))).collect()

    assert list(full.columns) == ["id", "name", "qty"]
