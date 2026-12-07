"""Where a gzip-compressed output actually lands, and what the run says it is.

`compression: gzip` on a `json` or `csv` output appends `.gz` to the path the
user configured, so `path: results.json` produces `results.json.gz`. That is
a reasonable choice and it makes the message the only way anyone finds the
file: a user who configured `results.json` and is told "Results written to
results.json" will look for a file that does not exist.

The rule -- append `.gz` unless it is already there -- is written three times:
once where the file is opened, and once in each of the json and csv success
messages. A mutation baseline on `output/plugins.py` left all three alive,
which is what three copies of one rule tend to do. Dropping the `not` makes
the suffix append only when it is *already* present, so a configured
`results.json` is written, gzip-compressed, under the name `results.json` --
a file no tool will decompress by extension -- while `results.json.gz`
becomes `results.json.gz.gz`.

The written bytes are decompressed and parsed here rather than merely counted,
because "a file exists at that path" is true of a plain-text file with a `.gz`
name, which is the other half of the same mistake.
"""

from __future__ import annotations

import csv
import gzip
import io
import json

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.output.plugins import CsvOutput, JsonOutput

FRAME = pl.DataFrame(
    {"metric": ["row_count", "null_count"], "value": [100, 0], "passed": [True, False]}
)


def result() -> ValidationResult:
    return ValidationResult(results=FRAME)


def write(plugin, path, capsys, **extra) -> str:
    plugin.write(result(), {"path": str(path), "compression": "gzip", **extra})
    return capsys.readouterr().out


class TestTheFileLandsWhereTheNameSaysItDoes:
    @pytest.mark.parametrize(
        ("plugin", "stem"), [(JsonOutput(), "r.json"), (CsvOutput(), "r.csv")]
    )
    def test_a_plain_name_gains_the_suffix(self, plugin, stem, tmp_path, capsys):
        write(plugin, tmp_path / stem, capsys)

        assert (tmp_path / f"{stem}.gz").exists(), sorted(
            p.name for p in tmp_path.iterdir()
        )
        assert not (tmp_path / stem).exists(), (
            f"{stem} was written gzip-compressed under a name nothing will "
            "decompress by extension"
        )

    @pytest.mark.parametrize(
        ("plugin", "name"), [(JsonOutput(), "r.json.gz"), (CsvOutput(), "r.csv.gz")]
    )
    def test_a_name_that_already_says_gz_is_not_doubled(
        self, plugin, name, tmp_path, capsys
    ):
        write(plugin, tmp_path / name, capsys)

        assert (tmp_path / name).exists(), sorted(p.name for p in tmp_path.iterdir())
        assert not (tmp_path / f"{name}.gz").exists()


class TestTheMessageNamesTheFileThatExists:
    """The message is how anyone finds a file whose name they did not choose."""

    @pytest.mark.parametrize(
        ("plugin", "stem"), [(JsonOutput(), "r.json"), (CsvOutput(), "r.csv")]
    )
    def test_it_reports_the_suffixed_name(self, plugin, stem, tmp_path, capsys):
        printed = write(plugin, tmp_path / stem, capsys)

        assert f"{stem}.gz" in printed, printed

    @pytest.mark.parametrize(
        ("plugin", "name"), [(JsonOutput(), "r.json.gz"), (CsvOutput(), "r.csv.gz")]
    )
    def test_it_does_not_double_the_suffix_either(self, plugin, name, tmp_path, capsys):
        printed = write(plugin, tmp_path / name, capsys)

        assert f"{name}.gz" not in printed, printed
        assert name in printed, printed

    @pytest.mark.parametrize(
        ("plugin", "stem"), [(JsonOutput(), "r.json"), (CsvOutput(), "r.csv")]
    )
    def test_a_long_path_is_printed_on_one_line(self, plugin, stem, tmp_path, capsys):
        """Without a terminal the console is 120 columns wide, and a Windows
        runner's temp directory alone is nearly that. Rich wrapped the path
        mid-name, so the line a reader copied named no file."""
        # Only as deep as it takes: Windows refuses paths over 260 characters.
        deep = tmp_path
        while len(str(deep / f"{stem}.gz")) <= 125:
            deep = deep / "a_long_directory_name"
        deep.mkdir(parents=True, exist_ok=True)
        written = deep / f"{stem}.gz"

        printed = write(plugin, deep / stem, capsys)

        assert str(written) in printed.splitlines()[-1], printed


class TestTheBytesAreReallyCompressed:
    """A `.gz` name on a plain-text file is the other half of the mistake."""

    def test_the_json_decompresses_and_parses(self, tmp_path, capsys):
        write(JsonOutput(), tmp_path / "r.json", capsys)

        with gzip.open(tmp_path / "r.json.gz", "rt", encoding="utf-8") as handle:
            payload = json.load(handle)

        rows = payload["results"] if isinstance(payload, dict) else payload
        assert [row["metric"] for row in rows] == ["row_count", "null_count"]

    def test_the_csv_decompresses_and_reads_back(self, tmp_path, capsys):
        write(CsvOutput(), tmp_path / "r.csv", capsys)

        with gzip.open(tmp_path / "r.csv.gz", "rt", encoding="utf-8") as handle:
            rows = list(csv.DictReader(io.StringIO(handle.read())))

        assert [row["metric"] for row in rows] == ["row_count", "null_count"]

    def test_an_uncompressed_output_is_untouched(self, tmp_path, capsys):
        """The control: the suffix and the compression belong to `gzip`, not
        to writing a file at all."""
        JsonOutput().write(result(), {"path": str(tmp_path / "plain.json")})
        capsys.readouterr()

        assert (tmp_path / "plain.json").exists()
        assert not (tmp_path / "plain.json.gz").exists()
        json.loads((tmp_path / "plain.json").read_text(encoding="utf-8"))
