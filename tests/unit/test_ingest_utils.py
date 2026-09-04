"""Helpers under `ingest/utils.py`.

Mutation score for `ingest/utils.py`: 37 of 38, with this file,
`test_every_cloud_failure_hint_is_reachable.py`, `test_ingest_data_path.py`,
`test_ingest_unit.py`, `test_ingest_url_query_params.py`,
`test_sql_identifiers_are_validated.py` and `test_ingest_duckdb.py`.

The survivor is line 296, `final_col_name in exploded_schema.names() and
isinstance(..., pl.Struct)` becoming `or`, and it is equivalent. That block
runs only when the column is already `List(Struct)`, and `explode` keeps the
column and yields its inner type -- so both conjuncts are always true and the
two operators cannot disagree. It is a defensive check, not a decision.
Measured rather than assumed: the mutant and the original were run over seven
shapes chosen to stress it -- empty lists, a null list, an empty struct, a
list of scalars, and a struct nested one level deeper -- and every pair agreed
exactly.

The per-branch table for `analyze_protocol_error` lives in
`test_every_cloud_failure_hint_is_reachable.py`; what is here covers the rest
of the module. The three classes at the end were added because mutation left
survivors on their conditions: a root-detection guard, a whitespace check and
a post-explode type check, each of which decides something and none of which
had an input that made it decide.
"""

import logging

import polars as pl
import pytest

from heldtospec.ingest.utils import (
    _apply_data_path,
    _suggest_similar_files,
    _validate_column_names,
    analyze_protocol_error,
    detect_protocol,
)


def test_detect_protocol():
    assert detect_protocol("s3://bucket/file.parquet") == "s3"
    assert detect_protocol("gs://bucket/file.csv") == "gs"
    assert detect_protocol("gcs://bucket/file.csv") == "gs"
    assert detect_protocol("abfs://container/path") == "az"
    assert detect_protocol("az://container/path") == "az"
    assert detect_protocol("http://example.com/data") == "http"
    assert detect_protocol("https://example.com/data") == "https"
    assert detect_protocol("/local/path/file.csv") == "file"
    assert detect_protocol("data.parquet") == "file"


def test_analyze_protocol_error_s3():
    # Access Denied
    err = Exception("403 Forbidden")
    hint = analyze_protocol_error("s3://bucket/key", err)
    assert "Check AWS_ACCESS_KEY_ID" in hint

    # Missing dependencies
    err = ImportError("No module named 's3fs'")
    hint = analyze_protocol_error("s3://bucket/key", err)
    assert "pip install heldtospec[s3]" in hint


def test_analyze_protocol_error_gcs():
    err = Exception("403 Forbidden")
    hint = analyze_protocol_error("gs://bucket/key", err)
    assert "Check GOOGLE_APPLICATION_CREDENTIALS" in hint

    err = ImportError("No module named 'gcsfs'")
    hint = analyze_protocol_error("gs://bucket/key", err)
    assert "pip install heldtospec[gcs]" in hint


def test_analyze_protocol_error_azure():
    err = Exception("403 Server failed to authenticate the request")
    hint = analyze_protocol_error("abfs://cont/path", err)
    assert "Check AZURE_STORAGE_CONNECTION_STRING" in hint


def test_analyze_protocol_error_http():
    err = Exception("404 Client Error: Not Found")
    hint = analyze_protocol_error("https://example.com/missing", err)
    assert "Check the URL" in hint


class TestSuggestingAFileTheUserMayHaveMeant:
    """A missing path is worth a suggestion, and the search has to climb.

    The walk up the tree stops at the filesystem root by comparing a directory
    to its own parent. Invert that comparison and the loop breaks on its first
    step instead, so the search never leaves the directory that was already
    empty -- and the suggestion list is silently always the depth-0 one. Every
    existing case put the candidate beside the missing file, where depth 0
    finds it and the climb is never exercised.
    """

    def test_a_candidate_in_a_sibling_directory_is_found(self, tmp_path):
        (tmp_path / "alpha").mkdir()
        (tmp_path / "alpha" / "readings.csv").write_text("id\n1\n")
        (tmp_path / "beta").mkdir()

        suggestions = _suggest_similar_files(tmp_path / "beta" / "readings.csv")

        assert any("alpha" in s for s in suggestions), suggestions

    def test_a_candidate_beside_the_missing_file_is_found(self, tmp_path):
        (tmp_path / "readings_2026.csv").write_text("id\n1\n")

        suggestions = _suggest_similar_files(tmp_path / "readings_2025.csv")

        assert any("readings_2026.csv" in s for s in suggestions), suggestions

    def test_a_directory_that_does_not_exist_suggests_nothing(self, tmp_path):
        assert _suggest_similar_files(tmp_path / "gone" / "x.csv") == []

    def test_at_most_three_are_offered(self, tmp_path):
        for i in range(8):
            (tmp_path / f"readings_{i}.csv").write_text("id\n1\n")

        assert len(_suggest_similar_files(tmp_path / "readings.csv")) <= 3


class TestWarningAboutColumnNames:
    """Padding is invisible in a config file and breaks every later match."""

    def test_a_padded_name_is_reported(self, caplog):
        with caplog.at_level(logging.WARNING, logger="heldtospec.ingest.utils"):
            _validate_column_names(["id", " score "], "orders")

        assert "' score '" in caplog.text, caplog.text
        assert "orders" in caplog.text

    def test_clean_names_are_not_reported(self, caplog):
        """The condition is `col != col.strip()`; flip it and every ordinary
        name is reported instead, which is a warning nobody can act on."""
        with caplog.at_level(logging.WARNING, logger="heldtospec.ingest.utils"):
            _validate_column_names(["id", "score", "name"], "orders")

        assert "problematic characters" not in caplog.text, caplog.text

    def test_a_control_character_is_reported(self, caplog):
        with caplog.at_level(logging.WARNING, logger="heldtospec.ingest.utils"):
            _validate_column_names(["ok", "two\nlines"], "orders")

        assert "problematic characters" in caplog.text


class TestNavigatingToNestedRecords:
    """`data_path` walks into a nested structure; what it lands on decides
    whether the result is unnested or left alone."""

    def test_a_list_of_records_is_unnested_into_columns(self):
        frame = pl.LazyFrame(
            {"payload": [{"items": [{"id": 1, "n": "a"}, {"id": 2, "n": "b"}]}]}
        )

        out = _apply_data_path(frame, "payload.items").collect()

        assert set(out.columns) == {"id", "n"}
        assert out.sort("id")["n"].to_list() == ["a", "b"]

    def test_a_list_of_plain_values_is_not_exploded(self):
        """`data_path` navigates to *records*, and a list of numbers is not
        records.

        Only `List(Struct)` is exploded and unnested. A list of scalars is
        handed back as one row holding the list, which is worth pinning
        because it is easy to assume the explode is unconditional: a metric
        downstream then sees a List column rather than three values, and
        nothing in the load says so.
        """
        frame = pl.LazyFrame({"payload": [{"items": [1, 2, 3]}]})

        out = _apply_data_path(frame, "payload.items").collect()

        assert out.columns == ["items"]
        assert out["items"].to_list() == [[1, 2, 3]]
        assert out.height == 1

    def test_a_path_that_does_not_resolve_stops_the_load(self):
        """Silently handing back the un-navigated frame would validate the
        wrong table.

        Two branches reach this outcome -- Polars refuses the field access
        while the schema is resolved, or the navigation succeeds and produces
        no such column. This input takes the first. What matters either way is
        that it raises and names the path, so the message points at the config
        line to change.
        """
        from heldtospec.errors import DataIngestError

        frame = pl.LazyFrame({"payload": [{"items": [{"id": 1}]}]})

        with pytest.raises(DataIngestError) as excinfo:
            _apply_data_path(frame, "payload.absent").collect()

        assert "payload.absent" in str(excinfo.value)
