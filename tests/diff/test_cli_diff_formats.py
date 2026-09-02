"""`heldtospec diff` must read the formats heldtospec ingests, and be gateable in CI.

`_load_dataset` dispatched on the suffix by hand - `.csv`, `.parquet`,
`.json` - and fell back to "try parquet, then try CSV" for anything else. CSV
does not fail on non-tabular input, so a `.jsonl` file was read with its first
JSON line as the *column name*::

    a.jsonl: really rows=2 cols=['id']
             diff read  rows=1 cols=['{"id":1}']

Both sides produced the same bogus column, so the report said "No schema
changes detected" over wrong row counts - worse than an error, because it
looks like an answer.

Separately, `heldtospec diff` exited 0 whether or not anything differed, so CI had
nothing to gate on. `--exit-code` follows `git diff --exit-code`; it is opt-in
so existing pipelines keep their exit codes.
"""

import argparse

import polars as pl
import pytest

from heldtospec.cli.diff import _load_dataset, handle_diff_command
from heldtospec.errors import ExitCode


@pytest.fixture
def datasets(tmp_path):
    pl.DataFrame({"id": [1, 2, 3], "v": [10, 20, 30]}).write_csv(tmp_path / "a.csv")
    pl.DataFrame({"id": [1, 2, 3], "v": [10, 20, 30], "extra": [1, 2, 3]}).write_csv(
        tmp_path / "b.csv"
    )
    pl.DataFrame({"id": [1, 2]}).write_ndjson(tmp_path / "a.jsonl")
    pl.DataFrame({"id": [1, 2, 3, 4]}).write_ndjson(tmp_path / "b.jsonl")
    pl.DataFrame({"id": [1, 2, 3]}).write_parquet(tmp_path / "a.parquet")
    return tmp_path


def _args(old, new, **kwargs):
    return argparse.Namespace(
        old=str(old),
        new=str(new),
        schema_only=kwargs.pop("schema_only", False),
        format=kwargs.pop("format", "console"),
        exit_code=kwargs.pop("exit_code", False),
    )


class TestLoading:
    @pytest.mark.parametrize("name", ["a.csv", "a.jsonl", "a.parquet"])
    def test_formats_ingest_supports_are_read_correctly(self, datasets, name):
        loaded = _load_dataset(str(datasets / name))
        assert loaded.columns == ["id"] or loaded.columns == ["id", "v"]
        for col in loaded.columns:
            assert "{" not in col, f"{name} parsed as CSV: column {col!r}"

    def test_jsonl_row_count_is_right(self, datasets):
        """The specific defect: off by one, because line 1 became the header."""
        assert _load_dataset(str(datasets / "a.jsonl")).height == 2
        assert _load_dataset(str(datasets / "b.jsonl")).height == 4

    def test_unsupported_format_raises_clearly(self, datasets):
        notes = datasets / "notes.txt"
        notes.write_text("just prose\n", encoding="utf-8")
        with pytest.raises(ValueError, match="Unsupported file type"):
            _load_dataset(str(notes))

    def test_missing_file_raises_clearly(self, datasets):
        with pytest.raises(ValueError, match="Not a file"):
            _load_dataset(str(datasets / "nope.csv"))


class TestExitCode:
    def test_default_still_exits_zero_when_datasets_differ(self, datasets):
        """Unchanged default - existing pipelines must keep their exit codes."""
        assert handle_diff_command(_args(datasets / "a.csv", datasets / "b.csv")) == 0

    def test_exit_code_flag_reports_differences(self, datasets):
        result = handle_diff_command(
            _args(datasets / "a.csv", datasets / "b.csv", exit_code=True)
        )
        assert result == 1

    def test_exit_code_flag_is_zero_for_identical_datasets(self, datasets):
        result = handle_diff_command(
            _args(datasets / "a.csv", datasets / "a.csv", exit_code=True)
        )
        assert result == 0

    def test_row_count_difference_alone_is_a_difference(self, datasets):
        """Schemas match; only the row count differs."""
        result = handle_diff_command(
            _args(datasets / "a.jsonl", datasets / "b.jsonl", exit_code=True)
        )
        assert result == 1

    def test_schema_only_still_detects_a_schema_change(self, datasets):
        result = handle_diff_command(
            _args(
                datasets / "a.csv",
                datasets / "b.csv",
                exit_code=True,
                schema_only=True,
            )
        )
        assert result == 1

    def test_a_load_failure_reports_data_error(self, datasets):
        result = handle_diff_command(_args(datasets / "nope.csv", datasets / "a.csv"))
        assert result == ExitCode.DATA_ERROR
