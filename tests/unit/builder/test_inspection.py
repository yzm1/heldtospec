"""Schema inspection must agree with what heldtospec can actually ingest.

`inspect_file_schema` kept its own hand-written list of formats -
csv/parquet/jsonl/arrow - and fell back to `pl.scan_csv` for anything else.
That fallback does not fail on non-tabular input; it parses whatever it is
given. So a `.json` file, which heldtospec ingests through `JsonPlugin`, was
inspected as CSV and reported columns::

    ['[{"id": 1', ' "name": "alice"}', ' {"id": 2', ' "name": "bob"}]']

Those were offered to the user as "columns to load" and written into the
generated config. Prose in a `.txt` file became columns the same way.

The supported formats are decided by the ingest plugin registry and the loader
registry, both extensible at runtime via entry points, so no list kept here
can stay correct. Inspection now delegates.
"""

import json

import polars as pl
import pytest

from heldtospec.builder.utils.inspection import inspect_file_schema


@pytest.fixture
def files(tmp_path):
    pl.DataFrame({"id": [1, 2], "name": ["a", "b"]}).write_csv(tmp_path / "t.csv")
    pl.DataFrame({"id": [1, 2], "name": ["a", "b"]}).write_parquet(
        tmp_path / "t.parquet"
    )
    (tmp_path / "t.jsonl").write_text(
        '{"id":1,"name":"a"}\n{"id":2,"name":"b"}\n', encoding="utf-8"
    )
    (tmp_path / "t.json").write_text(
        json.dumps([{"id": 1, "name": "alice"}, {"id": 2, "name": "bob"}]),
        encoding="utf-8",
    )
    (tmp_path / "t.tsv").write_text("id\tname\n1\ta\n2\tb\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text(
        "this is just prose, not a table at all\n", encoding="utf-8"
    )
    return tmp_path


@pytest.mark.parametrize("name", ["t.csv", "t.parquet", "t.jsonl", "t.json", "t.tsv"])
def test_supported_formats_report_their_real_columns(files, name):
    assert inspect_file_schema(str(files / name)) == ["id", "name"]


def test_json_is_not_parsed_as_csv(files):
    """The specific defect: JSON structure leaking in as column names."""
    cols = inspect_file_schema(str(files / "t.json"))
    assert cols == ["id", "name"]
    for col in cols:
        assert not any(ch in col for ch in '{}[]"'), (
            f"column name {col!r} contains JSON structure - parsed as CSV"
        )


def test_unsupported_format_reports_nothing_rather_than_prose(files):
    """Returning [] has a handled path in the wizard; inventing columns does not."""
    assert inspect_file_schema(str(files / "notes.txt")) == []


def test_missing_file_returns_empty(files):
    assert inspect_file_schema(str(files / "does_not_exist.csv")) == []


def test_a_directory_is_not_treated_as_a_file(files):
    assert inspect_file_schema(str(files)) == []


def test_inspection_matches_what_ingest_would_load(files):
    """The invariant behind the fix, asserted directly."""
    from heldtospec.config import DataSourceDefinition
    from heldtospec.dag import build_dataset

    for name in ("t.csv", "t.json", "t.jsonl", "t.parquet", "t.tsv"):
        inspected = inspect_file_schema(str(files / name))
        loaded = (
            build_dataset(
                DataSourceDefinition(
                    name="d", files=[{"alias": "main", "path": str(files / name)}]
                )
            )
            .collect_schema()
            .names()
        )
        assert inspected == list(loaded), (
            f"{name}: wizard shows {inspected}, ingest yields {list(loaded)}"
        )


def test_corrupt_file_of_a_supported_type_degrades_to_empty(tmp_path):
    """A malformed file must not abort the wizard."""
    bad = tmp_path / "broken.parquet"
    bad.write_text("this is not parquet at all", encoding="utf-8")
    assert inspect_file_schema(str(bad)) == []
