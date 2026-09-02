"""The Python examples in `LIBRARY_USAGE.md` must still work.

`docs/CLI.md`'s commands are checked against the real parser, and two specific
sections of `CUSTOM_METRICS.md` and `FEATURES.md` are executed. The nine Python
blocks in `LIBRARY_USAGE.md` - the primary API documentation - were not, and this
session edited that file twice: finding 447 added `message` to the documented
violation keys, and finding 453 documented the `sampling` metadata field. A stale
example there teaches the wrong API to everyone who reads it first.

Checked before writing this: all of them are correct today. The blocks that can
run standalone pass, and the two that fail do so only for want of context - one
reads `data/customers.csv`, the other continues from a previous block's
`result`. This supplies both, so the examples are exercised rather than excused.

Blocks are run in document order against one shared namespace, which is how a
reader encounters them: a later block that uses `result` is *meant* to follow an
earlier one that defines it. That also means a block which silently stopped
producing `result` would break its successors here, which is the point.
"""

import re
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCUMENT = REPO_ROOT / "docs" / "LIBRARY_USAGE.md"


def _blocks():
    text = DOCUMENT.read_text(encoding="utf-8")
    return [
        textwrap.dedent(block)
        for block in re.findall(r"```python\n(.*?)```", text, flags=re.DOTALL)
    ]


@pytest.fixture
def documented_workspace(tmp_path, monkeypatch):
    """The files the examples name, so they can run as written."""
    import polars as pl

    (tmp_path / "data").mkdir()
    pl.DataFrame(
        {"customer_id": [1, 2, 3], "email": ["a@b.c", "d@e.f", None]}
    ).write_csv(tmp_path / "data" / "customers.csv")

    pl.DataFrame({"amount": [1.0, 2.0, 3.0]}).write_parquet(tmp_path / "data.parquet")
    (tmp_path / "heldtospec.yaml").write_text(
        "sources: [{name: s, files: [{alias: a, path: data.parquet}]}]\n"
        "validate:\n"
        "  - {name: t, dataset: s, scope: each_column, checks: [column_mean]}\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_the_document_still_has_examples():
    """Without this, a renamed file or changed fence style makes the sweep below
    pass having run nothing."""
    assert len(_blocks()) >= 8, len(_blocks())


def test_every_example_runs(documented_workspace):
    """Executed in document order against one namespace, as a reader meets
    them."""
    namespace: dict = {}
    for index, source in enumerate(_blocks()):
        try:
            exec(
                compile(source, f"<LIBRARY_USAGE.md block {index}>", "exec"), namespace
            )
        except Exception as error:  # noqa: BLE001 - the failure is the report
            pytest.fail(
                f"block {index} of docs/LIBRARY_USAGE.md failed: "
                f"{type(error).__name__}: {error}\n\n{source}"
            )


def test_the_documented_violation_keys_are_real(documented_workspace):
    """Finding 447 added `message` to the documented keys. The document names
    them in prose, so this checks the object rather than trusting the text."""
    import heldtospec

    result = heldtospec.validate("heldtospec.yaml")
    documented = {"metric", "column", "value", "threshold_type", "threshold", "message"}
    text = DOCUMENT.read_text(encoding="utf-8")
    for key in documented:
        assert f"`{key}`" in text, f"{key} is produced but no longer documented"
    if result.violations:
        assert documented <= set(result.violations[0])


def test_the_documented_envelope_fields_are_real(documented_workspace):
    """Every field the document names as part of the serialized envelope has to
    exist in one."""
    import heldtospec

    envelope = heldtospec.validate("heldtospec.yaml").to_dict()
    for field in ("schema_version", "records", "validation_status", "metadata"):
        assert field in envelope, f"{field} is documented but absent from to_dict()"
