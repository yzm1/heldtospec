"""Non-security hashes must be marked as such.

Two `hashlib.md5()` calls existed, both as fingerprints rather than digests:
a config-change hash in `cli/runner.py` (`--store-results`) and the schema
cache key in `schema_cache.py`. On a FIPS-enabled interpreter a bare
`hashlib.md5()` raises `ValueError: [digital envelope routines] unsupported`,
which would break `--store-results` and schema caching outright on a compliant
host - for hashes that were never security-relevant.

`usedforsecurity=False` (Python 3.9+) is the documented way to say so. This
environment does not enforce FIPS, so the tests assert the call is *marked*
rather than trying to simulate a FIPS build.
"""

import hashlib
import inspect
import re

import pytest

MODULES = [
    "heldtospec.cli.runner",
    "heldtospec.schema_cache",
]


def test_the_flag_is_supported_here():
    """Guards the tests below - they would be vacuous on an older Python."""
    hashlib.md5(b"x", usedforsecurity=False)


@pytest.mark.parametrize("module_name", MODULES)
def test_no_unmarked_md5_or_sha1(module_name):
    module = __import__(module_name, fromlist=["_"])
    # Comments are stripped first: the explanatory notes beside these calls
    # mention `hashlib.md5()` themselves, and matching those is a false
    # positive - which is exactly what the first version of this test did.
    source = "\n".join(
        line.split("#", 1)[0] for line in inspect.getsource(module).splitlines()
    )

    for match in re.finditer(r"hashlib\.(md5|sha1)\s*\(", source):
        # Take the call and a generous slice after it, since the arguments
        # may be wrapped across lines.
        tail = source[match.start() : match.start() + 220]
        assert "usedforsecurity=False" in tail, (
            f"{module_name}: unmarked hashlib.{match.group(1)}() - "
            f"raises on a FIPS-enabled interpreter"
        )


def test_schema_cache_still_round_trips(tmp_path):
    """The hash change must not alter cache behaviour."""
    import polars as pl

    from heldtospec.schema_cache import SchemaCache

    data = tmp_path / "d.csv"
    data.write_text("a,b\n1,2\n", encoding="utf-8")
    cache = SchemaCache(cache_dir=tmp_path / "cache")

    schema = pl.read_csv(data).schema
    cache.save(data, schema)
    assert dict(cache.get(data) or {}) == dict(schema)


def test_cache_keys_are_stable_and_distinct(tmp_path):
    from heldtospec.schema_cache import SchemaCache

    cache = SchemaCache(cache_dir=tmp_path / "cache")
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"

    assert cache._generate_cache_key(a) == cache._generate_cache_key(a)
    assert cache._generate_cache_key(a) != cache._generate_cache_key(b)


# `MODULES` above is kept by hand, and a hand-kept list of places to look is
# only as good as someone's memory of adding to it. It already lists
# `heldtospec.cli.runner`, which no longer makes such a call, and it would not
# notice a new module that does. These sweep the tracked tree instead, so the
# invariant covers wherever the next call is written rather than wherever the
# last one was.

import subprocess  # noqa: E402
from pathlib import Path  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
_CALL = re.compile(r"hashlib\.(md5|sha1)\s*\(")


def _source_files() -> list[Path]:
    listing = subprocess.run(
        ["git", "ls-files", "src/heldtospec", "packages"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    return [REPO_ROOT / p for p in listing if p.endswith(".py")]


def _uncommented(path: Path) -> str:
    """Source with comments stripped, for the reason `MODULES` does it: the
    notes beside these calls mention `hashlib.md5()` and are not calls."""
    return "\n".join(
        line.split("#", 1)[0] for line in path.read_text(encoding="utf-8").splitlines()
    )


def _call_sites() -> list[tuple[Path, str, str]]:
    found = []
    for path in _source_files():
        source = _uncommented(path)
        for match in _CALL.finditer(source):
            found.append(
                (path, match.group(1), source[match.start() : match.start() + 220])
            )
    return found


def test_the_sweep_finds_something_to_check():
    """Without this the sweep below passes by finding nothing, which is how a
    scan quietly stops being a check."""
    assert _call_sites(), (
        "no hashlib.md5/sha1 calls found in the tracked tree - either they are "
        "all gone (delete this file) or the scan is broken"
    )


def test_every_md5_or_sha1_call_in_the_tree_is_marked():
    unmarked = [
        f"{path.relative_to(REPO_ROOT)}: hashlib.{algorithm}()"
        for path, algorithm, tail in _call_sites()
        if "usedforsecurity=False" not in tail
    ]
    assert not unmarked, (
        "unmarked non-security hash calls - these raise on a FIPS-enabled "
        "interpreter:\n" + "\n".join(unmarked)
    )
