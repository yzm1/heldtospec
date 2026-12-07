"""The schema cache must not serve a stale schema.

Validity was checked against `(size, st_mtime)`. `st_mtime` is a float in
seconds, so on a filesystem with coarse mtime granularity - or after any
restore that preserves mtime, which `rsync -a`, `tar -p` and `cp -p` all do -
a same-size rewrite compared equal and the cached schema was returned for
different content. Metrics then ran against the wrong dtypes.

`st_mtime_ns` is an exact integer at nanosecond resolution, which narrows the
window enormously at no cost. It is not sufficient on its own: metadata-
preserving deployment and restore tools can deliberately retain it.
"""

import concurrent.futures
import json
import logging
import os
import pathlib
import sys
import threading

import polars as pl
import pytest

import heldtospec.schema_cache as schema_cache_module
from heldtospec.schema_cache import SchemaCache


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


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="st_ctime is the creation time on Windows, so a rewrite whose mtime "
    "is put back leaves no trace in the metadata the cache compares",
)
def test_an_exact_mtime_restore_invalidates(cache, tmp_path):
    """A metadata-preserving rewrite must not make changed content a cache hit."""
    p = tmp_path / "d.csv"
    cache.save(p, _write(p, "a,b\n1,2\n"))
    st = p.stat()

    p.write_text("a,b\nx,y\n", encoding="utf-8")
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))

    assert cache.get(p) is None


def test_an_atomic_replacement_with_preserved_metadata_invalidates(cache, tmp_path):
    p = tmp_path / "d.csv"
    cache.save(p, _write(p, "a,b\n1,2\n"))
    st = p.stat()

    replacement = tmp_path / "replacement.csv"
    replacement.write_text("a,b\nx,y\n", encoding="utf-8")
    os.utime(replacement, ns=(st.st_atime_ns, st.st_mtime_ns))
    os.replace(replacement, p)

    assert p.stat().st_size == st.st_size
    assert p.stat().st_mtime_ns == st.st_mtime_ns
    assert cache.get(p) is None


def test_entries_without_the_complete_file_identity_are_stale(cache, tmp_path):
    p = tmp_path / "d.csv"
    cache.save(p, _write(p, "a,b\n1,2\n"))
    entry = next((tmp_path / "cachedir").glob("*.json"))
    payload = json.loads(entry.read_text(encoding="utf-8"))
    payload.pop("ctime_ns")
    entry.write_text(json.dumps(payload), encoding="utf-8")

    assert cache.get(p) is None


def test_concurrent_saves_use_independent_temporary_files(
    cache, tmp_path, monkeypatch, caplog
):
    """Two writers must not race over one fixed temporary pathname."""
    p = tmp_path / "d.csv"
    schema = _write(p, "a,b\n1,2\n")
    barrier = threading.Barrier(2)
    original_dump = schema_cache_module.json.dump

    def synchronized_dump(payload, stream):
        barrier.wait(timeout=5)
        original_dump(payload, stream)

    monkeypatch.setattr(schema_cache_module.json, "dump", synchronized_dump)
    with caplog.at_level(logging.WARNING, logger=schema_cache_module.__name__):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(cache.save, p, schema) for _ in range(2)]
            for future in futures:
                future.result(timeout=5)

    assert "Failed to save schema cache" not in caplog.text
    assert cache.get(p) == schema
    assert list((tmp_path / "cachedir").glob("*.tmp")) == []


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
    monkeypatch.setenv("HELDTOSPEC_SCHEMA_CACHE", "0")
    disabled = SchemaCache(cache_dir=tmp_path / "off")
    p = tmp_path / "d.csv"
    schema = _write(p, "a,b\n1,2\n")
    disabled.save(p, schema)
    assert disabled.get(p) is None


class TestTheFinalRenameOnWindows:
    """`_replace` retries the refusal Windows gives a concurrent rename, and
    only there."""

    @staticmethod
    def _refuses(times):
        calls = []

        def replace(source, target):
            calls.append((source, target))
            if len(calls) <= times:
                raise PermissionError(5, "Access is denied")

        return replace, calls

    def test_a_refusal_that_clears_is_retried(self, monkeypatch):
        replace, calls = self._refuses(times=2)
        monkeypatch.setattr(schema_cache_module.os, "replace", replace)
        monkeypatch.setattr(schema_cache_module.sys, "platform", "win32")
        monkeypatch.setattr(schema_cache_module.time, "sleep", lambda _s: None)

        schema_cache_module._replace("a.tmp", "a.json")

        assert len(calls) == 3

    def test_a_refusal_that_persists_is_raised(self, monkeypatch):
        replace, calls = self._refuses(times=99)
        monkeypatch.setattr(schema_cache_module.os, "replace", replace)
        monkeypatch.setattr(schema_cache_module.sys, "platform", "win32")
        monkeypatch.setattr(schema_cache_module.time, "sleep", lambda _s: None)

        with pytest.raises(PermissionError):
            schema_cache_module._replace("a.tmp", "a.json")

        assert len(calls) == schema_cache_module._REPLACE_ATTEMPTS

    def test_elsewhere_a_refusal_is_a_real_permission_error(self, monkeypatch):
        replace, calls = self._refuses(times=1)
        monkeypatch.setattr(schema_cache_module.os, "replace", replace)
        monkeypatch.setattr(schema_cache_module.sys, "platform", "linux")

        with pytest.raises(PermissionError):
            schema_cache_module._replace("a.tmp", "a.json")

        assert len(calls) == 1
