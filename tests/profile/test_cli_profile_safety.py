"""`heldtospec profile` must read what heldtospec reads, and survive what it prints.

`profile.py` kept its own format list with a "try parquet, then try CSV"
fallback. CSV does not fail on non-tabular input, so the fallback laundered
anything into a plausible frame::

    d.jsonl (4 rows)  -> profile reported Rows: 3   (line 1 eaten as header)
    notes.txt (prose) -> profile reported Rows: 0, Columns: 1, exit 0

A profile of a file heldtospec cannot read is worse than an error, because it
looks like an answer.

`profile_renderer.py` interpolated the dataset name and column names into Rich
markup, so a column called `a[/b]c` crashed the command, and `--format json`
emitted a bare `Infinity` for non-finite stats.
"""

import argparse
import io
import json

import polars as pl
import pytest
from rich.console import Console

from heldtospec.cli.profile import handle_profile_command

# `_load_dataframe` is new, so it is imported inside the tests that need it:
# a module-scope import of a newly added symbol turns every teeth check
# into a collection error and hides which behaviours actually regressed.
from heldtospec.cli.profile_renderer import render_profile
from heldtospec.errors import ExitCode
from heldtospec.profile.core import profile_table


@pytest.fixture
def datasets(tmp_path):
    pl.DataFrame({"id": [1, 2, 3], "v": [1.5, 2.5, 3.5]}).write_csv(tmp_path / "d.csv")
    pl.DataFrame({"id": [1, 2, 3, 4]}).write_ndjson(tmp_path / "d.jsonl")
    pl.DataFrame({"id": [1, 2, 3]}).write_parquet(tmp_path / "d.parquet")
    (tmp_path / "notes.txt").write_text("just prose\n", encoding="utf-8")
    return tmp_path


def _args(path, **kwargs):
    return argparse.Namespace(
        path=str(path),
        minimal=kwargs.pop("minimal", False),
        format=kwargs.pop("format", "console"),
    )


class TestLoading:
    def test_jsonl_row_count_is_right(self, datasets):
        """Off by one before: the first JSON line became a CSV header."""
        from heldtospec.cli.profile import _load_dataframe

        assert _load_dataframe(datasets / "d.jsonl").height == 4

    @pytest.mark.parametrize("name", ["d.csv", "d.jsonl", "d.parquet"])
    def test_supported_formats_load(self, datasets, name):
        from heldtospec.cli.profile import _load_dataframe

        assert _load_dataframe(datasets / name).height >= 3

    def test_an_unsupported_file_is_an_error(self, datasets, capsys):
        result = handle_profile_command(_args(datasets / "notes.txt"))
        assert result != ExitCode.SUCCESS, "profiled a file heldtospec cannot read"
        assert "Unsupported file type" in capsys.readouterr().out

    def test_a_missing_file_is_an_error(self, datasets):
        assert handle_profile_command(_args(datasets / "nope.csv")) != ExitCode.SUCCESS

    def test_a_real_profile_succeeds(self, datasets):
        """The risk of the checks is failing files that were fine."""
        assert handle_profile_command(_args(datasets / "d.csv")) == ExitCode.SUCCESS


def _render(profile, **kwargs) -> str:
    buf = io.StringIO()
    render_profile(profile, Console(file=buf, width=250, no_color=True), **kwargs)
    return buf.getvalue()


class TestRendererIsNotMarkup:
    @pytest.mark.parametrize("name", ["a[/b]c", "[red]x[/red]", "[bogus tag]", "c[0]"])
    def test_hostile_column_names_render_literally(self, name):
        profile = profile_table(pl.DataFrame({name: [1, 2, 3]}), name="d")
        out = _render(profile)
        assert name in out, f"{name!r} was swallowed as markup"

    def test_a_hostile_dataset_name_renders_literally(self):
        profile = profile_table(pl.DataFrame({"a": [1]}), name="ds a[/b]c")
        assert "a[/b]c" in _render(profile)

    def test_an_ordinary_profile_still_reads(self):
        profile = profile_table(pl.DataFrame({"customer_id": [1, 2]}), name="sales.csv")
        out = _render(profile)
        assert "sales.csv" in out and "customer_id" in out


class TestJsonOutputIsValid:
    @staticmethod
    def _strict(text):
        start = text.find("{")
        return json.loads(
            text[start:],
            parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)),
        )

    def test_non_finite_stats_do_not_break_json(self):
        profile = profile_table(pl.DataFrame({"v": [1.0, 2.0, float("inf")]}), name="d")
        self._strict(_render(profile, output_format="json"))

    def test_ordinary_json_is_unchanged(self):
        profile = profile_table(pl.DataFrame({"v": [1.0, 2.0]}), name="d")
        assert self._strict(_render(profile, output_format="json"))["name"] == "d"
