"""The shop window must name what the tool can actually read.

`README.md`'s "Supported Data Sources" is where someone deciding whether to try
HeldToSpec looks. It named eleven formats and omitted four the loader registry
already handles: Avro, Delta Lake, Iceberg and DuckDB. All four were documented
under `docs/`, so this was not a missing feature - it was a reader concluding
from the front page that a capability is absent.

Under-claiming is the milder failure; the test also guards the other direction,
because a README naming a format the registry cannot open sends someone to a
config that will not run.

Derived from `list_supported_extensions()`, which unions the loader registry
with the data-source plugins, so a format added later has to be mentioned or
explained here rather than quietly not being.
"""

import pathlib
import re

import pytest

from heldtospec.ingest import list_supported_extensions

README = pathlib.Path(__file__).resolve().parents[2] / "README.md"

#: Extension -> the word the README uses for it. One entry per format family.
FORMAT_NAMES = {
    ".csv": "CSV",
    ".tsv": "TSV",
    ".json": "JSON",
    ".jsonl": "JSONL",
    ".parquet": "Parquet",
    ".arrow": "Arrow",
    ".avro": "Avro",
    ".xlsx": "Excel",
    ".yaml": "YAML",
    ".toml": "TOML",
    ".xml": "XML",
    ".sqlite": "SQLite",
    ".delta": "Delta",
    ".iceberg": "Iceberg",
    ".duckdb": "DuckDB",
}

#: Aliases of a family already covered by the name above it.
ALIASES = {
    ".tab",
    ".ndjson",
    ".pq",
    ".parq",
    ".feather",
    ".ipc",
    ".xls",
    ".yml",
    ".sqlite3",
    ".db",
}


@pytest.fixture(scope="module")
def data_sources_section() -> str:
    text = README.read_text(encoding="utf-8")
    section = text.split("## Supported data sources", 1)[1]
    return section.split("\n## ", 1)[0]


def test_every_registered_format_is_named(data_sources_section):
    registered = set(list_supported_extensions()) - ALIASES
    unnamed = sorted(
        ext
        for ext in registered
        if FORMAT_NAMES.get(ext, "\0") not in data_sources_section
    )
    assert unnamed == [], (
        f"the loader registry handles these but the README does not mention "
        f"them: {unnamed}"
    )


def test_the_map_covers_every_registered_extension():
    """Guard: an extension missing from `FORMAT_NAMES` is skipped by the test
    above via the `\\0` default, so the map itself has to stay complete."""
    registered = set(list_supported_extensions()) - ALIASES
    unmapped = sorted(registered - set(FORMAT_NAMES))
    assert unmapped == [], f"add these to FORMAT_NAMES or ALIASES: {unmapped}"


def test_the_readme_claims_nothing_the_registry_cannot_open(data_sources_section):
    """The other direction: a named format with no loader sends a reader to a
    config that will not run."""
    registered = set(list_supported_extensions())
    for ext, name in FORMAT_NAMES.items():
        if re.search(rf"\b{re.escape(name)}\b", data_sources_section):
            assert ext in registered, (
                f"README names {name} but no loader is registered for {ext}"
            )


def test_the_section_was_actually_found(data_sources_section):
    """If the heading is renamed, the split above yields something useless and
    every assertion here becomes vacuous."""
    assert "Local Files" in data_sources_section
    assert len(data_sources_section) > 200
