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

#: Extensions whose loaders must return an unmaterialized scan. This is the
#: list `docs/PERFORMANCE.md` names, and the two must not drift apart.
LAZY_EXTENSIONS = (".csv", ".tsv", ".jsonl", ".ndjson", ".parquet", ".arrow", ".ipc")

#: Formats read into memory before HeldToSpec sees them. Recorded rather than
#: fixed: the parsers have no streaming reader, so this is a property of the
#: format, not a defect. It belongs in a test so that "which formats stream?"
#: has an answer that is checked rather than remembered.
EAGER_EXTENSIONS = (".toml",)


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory):
    root = tmp_path_factory.mktemp("lazy")
    frame = pl.DataFrame({"id": [1, 2, 3], "name": ["a", "b", "c"]})

    frame.write_csv(root / "f.csv")
    (root / "f.tsv").write_text("id\tname\n1\ta\n2\tb\n")
    frame.write_ndjson(root / "f.jsonl")
    (root / "f.ndjson").write_text((root / "f.jsonl").read_text())
    frame.write_parquet(root / "f.parquet")
    frame.write_ipc(root / "f.arrow")
    frame.write_ipc(root / "f.ipc")
    (root / "f.toml").write_text("[[rows]]\nid = 1\nname = 'a'\n")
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


@pytest.mark.parametrize("extension", EAGER_EXTENSIONS)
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
