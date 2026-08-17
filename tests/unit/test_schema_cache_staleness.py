"""The schema cache must not serve a stale schema.

Validity was checked against `(size, st_mtime)`. `st_mtime` is a float in
seconds, so on a filesystem with coarse mtime granularity - or after any
restore that preserves mtime, which `rsync -a`, `tar -p` and `cp -p` all do -
a same-size rewrite compared equal and the cached schema was returned for
different content. Metrics then ran against the wrong dtypes.

`st_mtime_ns` is an exact integer at nanosecond resolution, which narrows the
window enormously at no cost. It cannot defeat a deliberate `touch -r`, and no
cheap check can: verifying content would mean hashing the file, which defeats
the point of caching a multi-GB file's schema.
"""

import os
import pathlib

import polars as pl
import pytest

from quivra.schema_cache import SchemaCache


@pytest.fixture
def cache(tmp_path):
    return SchemaCache(cache_dir=tmp_path / "cachedir")


def _write(path: pathlib.Path, text: str) -> pl.Schema:
    path.write_text(text, encoding="utf-8")
    return pl.read_csv(path).schema


def test_unmodified_file_is_a_cache_hit(cache, tmp_path):
    """The cache must still work - the risk of this fix is disabling it."""
    p = tmp_path / "d.csv"
    schema = _write(p, "a,b\n1,2\n")
    cache.save(p, schema)

    hit = cache.get(p)
    assert hit is not None
    assert dict(hit) == dict(schema)


def test_same_size_rewrite_is_not_served(cache, tmp_path):
    """The staleness case: identical byte length, different content.

    This test used to restore the mtime with `os.utime(p, (atime, mtime))` -
    float seconds - and assert the stale schema was not served. That is flaky,
    not wrong-headed: converting `st_mtime_ns` to float seconds and back
    usually lands on a different nanosecond value, but sometimes round-trips
    exactly, and when it does the cache legitimately reports a hit. It failed
    once in a full-suite run for precisely that reason.

    So it now tests what the ns-resolution check actually guarantees - a
    same-size rewrite is detected - and the limitation the module docstring
    already admits is asserted separately below.
    """
    p = tmp_path / "d.csv"
    schema = _write(p, "a,b\n1,2\n")  # Int64 columns
    cache.save(p, schema)

    p.write_text("a,b\nx,y\n", encoding="utf-8")  # same length, String columns

    cached = cache.get(p)
    actual = pl.read_csv(p).schema
    assert cached is None or dict(cached) == dict(actual), (
        f"stale schema served: cached={dict(cached)} actual={dict(actual)}"
    )


def test_an_exact_mtime_restore_is_a_known_limitation(cache, tmp_path):
    """Restoring the mtime to the exact nanosecond defeats the check.

    The module docstring says so - "It cannot defeat a deliberate `touch -r`,
    and no cheap check can" - and this pins that behaviour so the limitation is
    recorded rather than rediscovered. If a future change starts detecting it
    (content hashing, an inode generation counter), this test should be updated
    deliberately, not silently.
    """
    p = tmp_path / "d.csv"
    cache.save(p, _write(p, "a,b\n1,2\n"))
    st = p.stat()

    p.write_text("a,b\nx,y\n", encoding="utf-8")
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))

    assert cache.get(p) is not None, (
        "an exact-nanosecond mtime restore is now detected - good, but the "
        "module docstring and this test say otherwise; update both"
    )


def test_changed_file_invalidates(cache, tmp_path):
    p = tmp_path / "d.csv"
    cache.save(p, _write(p, "a,b\n1,2\n"))
    p.write_text("a,b,c\n1,2,3\n", encoding="utf-8")
    assert cache.get(p) is None


def test_missing_file_returns_none(cache, tmp_path):
    assert cache.get(tmp_path / "nope.csv") is None


def test_save_leaves_no_temp_files(cache, tmp_path):
    """Writes go through a temp file + atomic replace."""
    p = tmp_path / "d.csv"
    cache.save(p, _write(p, "a,b\n1,2\n"))
    leftovers = list((tmp_path / "cachedir").glob("*.tmp"))
    assert leftovers == [], f"temp files left behind: {leftovers}"


def test_corrupt_cache_entry_is_not_fatal(cache, tmp_path):
    """A truncated entry must degrade to a miss, not raise."""
    p = tmp_path / "d.csv"
    cache.save(p, _write(p, "a,b\n1,2\n"))
    for entry in (tmp_path / "cachedir").glob("*.json"):
        entry.write_text('{"partial": ', encoding="utf-8")
    assert cache.get(p) is None


def test_cache_can_be_disabled_by_env(tmp_path, monkeypatch):
    monkeypatch.setenv("QUIVRA_SCHEMA_CACHE", "0")
    disabled = SchemaCache(cache_dir=tmp_path / "off")
    p = tmp_path / "d.csv"
    schema = _write(p, "a,b\n1,2\n")
    disabled.save(p, schema)
    assert disabled.get(p) is None
