"""Formats documented as lazy must not quietly become eager.

`docs/PERFORMANCE.md` tells operators that Parquet, CSV, JSONL, Arrow IPC and
TSV "can benefit from Polars predicate and projection pushdown", which is the
whole answer to "can HeldToSpec read a file larger than memory". That promise
rests on the loader calling `pl.scan_*` rather than `pl.read_*`.

Nothing enforced it. Swapping `scan_csv` for `read_csv` returns identical
values for every metric in the suite, so every existing test passes while a
3GB source silently starts being materialized in full. The failure is a
memory profile, and no assertion in this repository looks at one.

The discriminator is the query plan. A lazy scan shows the source::

    Csv SCAN [/tmp/.../f.csv]

An already-materialized frame shows the data instead::

    DF ["id", "name"]; PROJECT */2 COLUMNS

That is checked here rather than the memory profile itself, because it is
exact, fast, and fails for the right reason -- a peak-RSS assertion would be
slow, machine-dependent, and would not say what broke.
"""

import polars as pl
import pytest

from heldtospec.ingest.loaders import get_loader

#: Extensions whose loaders must return an unmaterialized scan. The five
#: `docs/PERFORMANCE.md` names, plus the aliases that resolve to the same
#: loaders -- `.tab`, `.parq`, `.pq` and `.feather` were lazy all along and
#: absent from this list, so somebody reading it would have concluded a
#: `.pq` file was materialised.
LAZY_EXTENSIONS = (
    ".arrow",
    ".csv",
    ".feather",
    ".ipc",
    ".jsonl",
    ".ndjson",
    ".parq",
    ".parquet",
    ".pq",
    ".tab",
    ".tsv",
)

#: Formats read into memory before HeldToSpec sees them. Recorded rather than
#: fixed: the parsers have no streaming reader, so this is a property of the
#: format, not a defect. It belongs in a test so that "which formats stream?"
#: has an answer that is checked rather than remembered.
EAGER_EXTENSIONS = (".avro", ".toml", ".xls", ".xlsx", ".xml")

#: `.xls` is the legacy binary workbook format and nothing here can write one
#: -- renaming an xlsx file does not produce one, and the reader rejects it,
#: correctly. Its classification is carried by
#: `test_the_legacy_workbook_shares_the_workbook_loader` instead of a fixture,
#: which is a stronger statement than a hand-written note: the two extensions
#: resolve to the same loader object, so whatever `.xlsx` does, `.xls` does.
NO_FIXTURE = (".xls",)

#: Handled by a data-source plugin rather than a file loader, so `get_loader`
#: returns None for them by design -- `list_supported_extensions` is the union
#: of both registries and says so. Their laziness is a question for that path,
#: not this one.
PLUGIN_HANDLED = (".json", ".yaml", ".yml")

#: The loader issues a query against an engine instead of scanning a file, so
#: "does it return a scan" is not the right question: what streams is the
#: engine's business, and it needs a database rather than a file to ask.
QUERY_BACKED = (".db", ".delta", ".duckdb", ".iceberg", ".sqlite", ".sqlite3")


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory):
    root = tmp_path_factory.mktemp("lazy")
    frame = pl.DataFrame({"id": [1, 2, 3], "name": ["a", "b", "c"]})

    frame.write_csv(root / "f.csv")
    for tabbed in ("f.tsv", "f.tab"):
        (root / tabbed).write_text("id\tname\n1\ta\n2\tb\n")
    frame.write_ndjson(root / "f.jsonl")
    (root / "f.ndjson").write_text((root / "f.jsonl").read_text())
    for parquet in ("f.parquet", "f.parq", "f.pq"):
        frame.write_parquet(root / parquet)
    for ipc in ("f.arrow", "f.ipc", "f.feather"):
        frame.write_ipc(root / ipc)
    frame.write_avro(root / "f.avro")
    (root / "f.toml").write_text("[[rows]]\nid = 1\nname = 'a'\n")
    (root / "f.xml").write_text("<rows><row><id>1</id><name>a</name></row></rows>")
    frame.write_excel(root / "f.xlsx")
    return root


def _plan(extension: str, root) -> str:
    loader = get_loader(extension)
    assert loader is not None, (
        f"no loader registered for {extension}; if support was removed, this "
        "list and docs/PERFORMANCE.md both need updating"
    )
    return loader(str(root / f"f{extension}")).explain()


@pytest.mark.parametrize("extension", LAZY_EXTENSIONS)
def test_documented_lazy_formats_return_an_unmaterialized_scan(extension, fixtures):
    plan = _plan(extension, fixtures)

    assert "SCAN" in plan, (
        f"{extension} no longer scans lazily -- its plan begins "
        f"{plan.strip().splitlines()[0]!r}. Every metric still returns the same "
        "value, so nothing else in this suite fails, but a file larger than "
        "memory is now read in full. docs/PERFORMANCE.md promises otherwise."
    )
    # `DF [` is how Polars renders a frame it already holds. Asserting its
    # absence as well means a plan that somehow contains both words cannot
    # pass by accident.
    assert "DF [" not in plan


@pytest.mark.parametrize(
    "extension", [e for e in EAGER_EXTENSIONS if e not in NO_FIXTURE]
)
def test_formats_without_a_streaming_reader_are_recorded_as_eager(extension, fixtures):
    """If one of these gains a lazy reader, move it -- do not delete the case.

    A format moving from eager to lazy is good news that should be documented
    in `docs/PERFORMANCE.md` at the same time, which a failure here prompts.
    """
    plan = _plan(extension, fixtures)

    assert "SCAN" not in plan, (
        f"{extension} now scans lazily. Move it to LAZY_EXTENSIONS and say so "
        "in docs/PERFORMANCE.md, where operators look to decide whether a "
        "large file is safe to point at."
    )


def test_the_lazy_list_matches_what_performance_md_promises():
    """The list above is only useful if it tracks the documentation.

    The prose names five formats. Any of them missing from `LAZY_EXTENSIONS`
    means the test stopped covering something the docs still promise.
    """
    import re
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / "docs" / "PERFORMANCE.md").read_text(
        encoding="utf-8"
    )
    # The phrase wraps across a line break in the source, so match on the
    # document with its whitespace collapsed rather than as it is laid out.
    flat = re.sub(r"\s+", " ", text)
    marker = "Lazy scan formats such as"
    assert marker in flat, (
        "docs/PERFORMANCE.md no longer contains the sentence naming the lazy "
        "scan formats; this test and that prose describe the same contract"
    )
    sentence = flat.split(marker, 1)[1].split(".", 1)[0]

    for name, extension in (
        ("Parquet", ".parquet"),
        ("CSV", ".csv"),
        ("JSONL", ".jsonl"),
        ("Arrow IPC", ".arrow"),
        ("TSV", ".tsv"),
    ):
        assert name in sentence, f"docs/PERFORMANCE.md no longer promises {name}"
        assert extension in LAZY_EXTENSIONS, (
            f"docs/PERFORMANCE.md promises {name} is lazy and this test does "
            "not check it"
        )


def test_every_supported_extension_has_a_recorded_answer():
    """ "Which formats stream?" must be answered for all of them, not a third.

    The four lists above previously covered eight of twenty-five extensions.
    The seventeen left out were not decided against -- nobody had looked, and
    four of them (`.tab`, `.parq`, `.pq`, `.feather`) turned out to be lazy
    while the documented list said nothing, which is precisely the "partial
    coverage of a set" shape this project has repeated.

    Derived from the registry so a newly registered extension has to be
    triaged the day it appears rather than joining the unexamined seventeen.
    """
    from heldtospec.ingest.loaders import list_supported_extensions

    classified = set(LAZY_EXTENSIONS + EAGER_EXTENSIONS + PLUGIN_HANDLED + QUERY_BACKED)
    supported = set(list_supported_extensions())

    assert supported - classified == set(), (
        "these extensions are supported and nobody has said whether they "
        f"stream: {sorted(supported - classified)}"
    )
    assert classified - supported == set(), (
        f"these are classified and no longer supported: {sorted(classified - supported)}"
    )


@pytest.mark.parametrize("extension", PLUGIN_HANDLED)
def test_a_plugin_handled_extension_has_no_file_loader(extension):
    """The reason they are excluded above, asserted rather than assumed.

    If one of these grows a loader, the exclusion stops being true and this
    says so instead of leaving it silently unswept.
    """
    assert get_loader(extension) is None, (
        f"{extension} now has a file loader; move it to LAZY_EXTENSIONS or "
        "EAGER_EXTENSIONS and say which it is"
    )


@pytest.mark.parametrize("extension", QUERY_BACKED)
def test_a_query_backed_extension_still_has_a_loader(extension):
    """The mirror: these are excluded from the scan check because they read
    through an engine, not because they are unsupported."""
    assert get_loader(extension) is not None


def test_the_legacy_workbook_shares_the_workbook_loader():
    """Why `.xls` is classified without being exercised.

    Nothing available here writes a legacy binary workbook, and renaming an
    xlsx file does not make one -- the reader rejects that, correctly. But
    both extensions resolve to the same loader object, so `.xlsx` being eager
    settles `.xls` too. If they ever stop sharing a loader, this fails and the
    classification needs its own evidence.
    """
    assert get_loader(".xls") is get_loader(".xlsx")
    assert ".xlsx" in EAGER_EXTENSIONS
