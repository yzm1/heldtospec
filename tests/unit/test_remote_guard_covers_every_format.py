"""The HTML guard must cover every format a loader can read.

`check_remote_source` refuses a remote source whose server answers with an
HTML content type where a data file was expected -- the captive portal or
expired session that returns a login page with `200`, which parses as a frame
of zero rows whose column name is the HTML.

The set of extensions it applied to was written by hand, and named `.parquet`,
`.tsv` and `.arrow` without their alias spellings `.pq`, `.parq`, `.tab` and
`.ipc`. The same file, fetched from the same server, was refused or accepted
depending only on how the URL spelled the extension. `.yaml`, `.yml`, `.toml`,
`.sqlite`, `.sqlite3`, `.db`, `.duckdb`, `.delta` and `.iceberg` were covered
by neither spelling, and `.orc` was named although no loader handles it.

It is derived from the loader registry now. `.xml` is the one deliberate
exclusion: an XHTML document is valid XML, and `application/xhtml+xml` is one
of the content types the guard refuses.
"""

from __future__ import annotations

import pytest

from heldtospec.ingest.loaders import list_supported_extensions
from heldtospec.ingest.remote_guard import _HTML_SHAPED_EXTENSIONS, _guarded_extensions


def _normalised() -> set[str]:
    return {
        extension.lower() if extension.startswith(".") else f".{extension.lower()}"
        for extension in list_supported_extensions()
    }


def test_there_are_formats_to_guard():
    """Guard: an empty registry would make the sweep below vacuous."""
    assert len(_normalised()) >= 15


@pytest.mark.parametrize("extension", sorted(_normalised()))
def test_every_loadable_extension_is_guarded_or_deliberately_excluded(extension: str):
    guarded = extension in _guarded_extensions()
    excluded = extension in _HTML_SHAPED_EXTENSIONS

    assert guarded or excluded, (
        f"a loader reads {extension}, and a server answering HTML for it would "
        "not be refused. Either the guard should cover it or it belongs in "
        "_HTML_SHAPED_EXTENSIONS with a reason."
    )


def test_alias_spellings_behave_like_the_format_they_alias():
    """The specific defect: `.parquet` was guarded and `.pq` was not."""
    guarded = _guarded_extensions()
    aliases = {
        ".pq": ".parquet",
        ".parq": ".parquet",
        ".ipc": ".arrow",
        ".tab": ".tsv",
    }

    disagreeing = {
        alias: canonical
        for alias, canonical in aliases.items()
        if (alias in guarded) != (canonical in guarded)
    }

    assert not disagreeing, disagreeing


def test_the_guard_names_nothing_no_loader_reads():
    """`.orc` was guarded and unreadable, which is a claim about support."""
    unreadable = sorted(_guarded_extensions() - _normalised())

    assert not unreadable, unreadable
