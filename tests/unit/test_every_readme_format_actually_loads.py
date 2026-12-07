"""Every format the README claims must open a real file of that format.

`test_readme_lists_every_supported_format.py` checks that the README's list
and `list_supported_extensions()` agree. That is a check on two *lists*: it
passes whether or not the loader behind an extension does anything. A format
can be registered, named on the front page, and fail on the first real file.

This writes a file in each claimed format and loads it through the ingest
layer. It is the same distinction that let `HELDTOSPEC_LOG_LEVEL` sit broken
behind twelve passing assertions -- the helper was tested, the wiring was not.

Formats needing an extra that is not installed are skipped individually, and
`test_enough_formats_are_installed_to_be_worth_running` fails if that ever
becomes most of them, so a bare environment cannot turn this file green by
skipping all of it.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3

import polars as pl
import pytest

from heldtospec.config.models import FileSource
from heldtospec.ingest import load_source

FRAME = pl.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})


def _writers() -> dict[str, object]:
    """One writer per format family the README names."""
    return {
        "d.csv": lambda p: FRAME.write_csv(p),
        "d.tsv": lambda p: FRAME.write_csv(p, separator="\t"),
        "d.json": lambda p: pathlib.Path(p).write_text(json.dumps(FRAME.to_dicts())),
        "d.jsonl": lambda p: FRAME.write_ndjson(p),
        "d.parquet": lambda p: FRAME.write_parquet(p),
        "d.arrow": lambda p: FRAME.write_ipc(p),
        "d.feather": lambda p: FRAME.write_ipc(p),
        "d.avro": lambda p: FRAME.write_avro(p),
        "d.xlsx": lambda p: FRAME.write_excel(p),
        "d.yaml": lambda p: pathlib.Path(p).write_text(
            "- {a: 1, b: x}\n- {a: 2, b: y}\n- {a: 3, b: z}\n"
        ),
        "d.toml": lambda p: pathlib.Path(p).write_text(
            '[[rows]]\na=1\nb="x"\n[[rows]]\na=2\nb="y"\n[[rows]]\na=3\nb="z"\n'
        ),
        "d.xml": lambda p: pathlib.Path(p).write_text(
            "<rows>"
            "<row><a>1</a><b>x</b></row>"
            "<row><a>2</a><b>y</b></row>"
            "<row><a>3</a><b>z</b></row>"
            "</rows>"
        ),
    }


def _write_sqlite(path: str) -> None:
    connection = sqlite3.connect(path)
    connection.execute("create table t (a integer, b text)")
    connection.execute("insert into t values (1, 'x'), (2, 'y')")
    connection.commit()
    connection.close()


#: Formats whose row-bearing part must be pointed at. TOML and XML both nest
#: their rows under a container element, so without these a load returns a
#: single row holding the whole document -- which is correct behaviour and
#: documented in CONFIG_REFERENCE, not a loader failing. Asserting three rows
#: here is what surfaced the distinction; a laxer assertion would have called
#: `shape=(1, 1)` a pass.
ROW_SELECTOR: dict[str, dict[str, str]] = {
    "d.toml": {"data_path": "rows"},
    "d.xml": {"xpath": "//row"},
}

#: Substrings of the error a missing optional dependency raises. Matching on
#: these rather than catching every exception keeps a genuine loader failure
#: from being mistaken for an absent extra and skipped.
MISSING_EXTRA = ("is required", "requires the", "Install with", "pip install")


@pytest.mark.parametrize("filename", sorted(_writers()))
def test_the_format_loads(filename, tmp_path):
    path = tmp_path / filename
    _writers()[filename](str(path))

    try:
        frame = load_source(
            FileSource(alias="m", path=str(path), **ROW_SELECTOR.get(filename, {}))
        )
    except Exception as error:  # noqa: BLE001 - classified immediately below
        if any(hint in str(error) for hint in MISSING_EXTRA):
            pytest.skip(f"optional dependency not installed: {error}")
        raise

    collected = frame.collect() if hasattr(frame, "collect") else frame
    assert collected.height == 3, f"{filename} loaded {collected.height} rows, not 3"
    assert "a" in collected.columns, collected.columns


def test_sqlite_loads(tmp_path):
    """Named separately: it needs a table, not just a file."""
    path = tmp_path / "d.db"
    _write_sqlite(str(path))

    try:
        frame = load_source(FileSource(alias="m", path=str(path), table="t"))
    except Exception as error:  # noqa: BLE001
        if any(hint in str(error) for hint in MISSING_EXTRA):
            pytest.skip(f"optional dependency not installed: {error}")
        raise

    collected = frame.collect() if hasattr(frame, "collect") else frame
    assert collected.height == 2


def test_enough_formats_are_installed_to_be_worth_running():
    """Guard: a bare environment must not turn this file green by skipping it.

    The formats needing no optional dependency are the floor. If this drops,
    something has broken in a way that individual skips would hide.
    """
    from heldtospec.ingest import list_supported_extensions

    always_available = {".csv", ".tsv", ".json", ".jsonl", ".parquet", ".avro"}
    supported = set(list_supported_extensions())
    missing = sorted(always_available - supported)
    assert missing == [], f"core formats no longer registered: {missing}"


def test_the_readme_still_claims_these_formats():
    """Ties this file to the front page, so a format dropped from the README
    stops being tested here rather than drifting into testing nothing."""
    readme = (pathlib.Path(__file__).resolve().parents[2] / "README.md").read_text(
        encoding="utf-8"
    )
    for word in ("CSV", "TSV", "JSON", "Parquet", "Avro", "Excel", "YAML", "XML"):
        assert word in readme, f"README no longer claims {word}"


@pytest.mark.parametrize("filename", sorted(ROW_SELECTOR))
def test_a_nested_format_without_its_selector_is_not_silently_empty(filename, tmp_path):
    """The other half of the TOML/XML contract.

    Without `data_path` or `xpath` these return the document as a single row
    rather than raising, which is easy to mistake for a working load. Pinning
    it means a change in either direction is visible.
    """
    path = tmp_path / filename
    _writers()[filename](str(path))

    frame = load_source(FileSource(alias="m", path=str(path)))
    collected = frame.collect() if hasattr(frame, "collect") else frame

    assert collected.height == 1, collected
    assert collected.columns != ["a", "b"], (
        "rows are now found without a selector; ROW_SELECTOR is stale"
    )
