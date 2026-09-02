import sys
from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.cli.main import main


def test_cli_generate_command(tmp_path):
    # Create a temporary config file
    config_path = tmp_path / "config.yaml"
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    config_content = """
data_sources:
  - name: ds1
    files:
      - alias: f1
        path: data.csv
        cols: ["col1", "col2"]

analysis_tasks:
  - name: check1
    dataset: ds1
    scope: each_column
    columns:
      col1: ["column_min", "column_max"]
      col2: ["column_uniqueness_percentage"]
    column_thresholds:
      col1:
        column_min: {min: 10}
        column_max: {max: 100}
"""
    config_path.write_text(config_content)

    # Mock sys.argv
    test_args = [
        "heldtospec",
        "generate",
        "-c",
        str(config_path),
        "--output",
        str(output_dir),
        "--rows",
        "ds1:20",
    ]

    with patch.object(sys, "argv", test_args):
        with pytest.raises(SystemExit) as cm:
            main()

        # Check exit code
        assert cm.value.code == 0

    # Check if file was created
    output_file = output_dir / "ds1.parquet"
    assert output_file.exists()

    # Verify content
    df = pl.read_parquet(output_file)
    assert df.height == 20
    assert "col1" in df.columns
    assert "col2" in df.columns
    assert df["col1"].min() >= 10
    assert df["col1"].max() <= 100


# --- Added by the cli/generate.py audit -----------------------------------
#
# handle_generate_command returned None on a config error while main.py called
# sys.exit(0), so a config that failed to load reported success. --rows was
# parsed with bare int() and split(":"), so `--rows abc` and `--rows d:1:2`
# produced raw ValueError tracebacks. A --rows entry naming a data source that
# is not in the config was silently dropped - no data, no message, exit 0.
# And when the planner found no columns to generate, an empty output directory
# was created and success reported.

import argparse

from heldtospec.errors import ExitCode


def _args(config, tmp_path, rows="10", **kwargs):
    return argparse.Namespace(
        config=[str(config)],
        output=str(kwargs.pop("output", tmp_path / "out")),
        rows=rows,
        seed=kwargs.pop("seed", 1),
        format=kwargs.pop("format", "csv"),
        preview=kwargs.pop("preview", False),
    )


@pytest.fixture
def generatable(tmp_path):
    """A config the planner can actually generate from (columns are known)."""
    cfg = tmp_path / "gen.yaml"
    cfg.write_text(
        "sources:\n"
        "  - name: d\n"
        "    files:\n"
        "      - alias: main\n"
        "        path: d.csv\n"
        "        cols: [id, amount]\n"
        "validate: []\n",
        encoding="utf-8",
    )
    return cfg


class TestRowSpecParsing:
    @pytest.mark.parametrize(
        "spec,expected_fragment",
        [
            ("abc", "must be a number"),
            ("d:1:2", "must be a number"),
            ("d:xyz", "must be a number"),
            ("nosuchds:50", "unknown data source"),
            (":5", "not 'dataset:count'"),
        ],
    )
    def test_bad_row_specs_are_reported(
        self, generatable, tmp_path, capsys, spec, expected_fragment
    ):
        from heldtospec.cli.generate import handle_generate_command

        result = handle_generate_command(_args(generatable, tmp_path, rows=spec))
        assert result != ExitCode.SUCCESS, f"{spec!r} was accepted"
        assert expected_fragment in capsys.readouterr().out

    def test_a_bare_count_applies_to_every_source(self, generatable, tmp_path):
        from heldtospec.cli.generate import _parse_row_counts

        assert _parse_row_counts("10", {"a", "b"}) == {"a": 10, "b": 10}

    def test_pairs_are_parsed(self, generatable, tmp_path):
        from heldtospec.cli.generate import _parse_row_counts

        assert _parse_row_counts("a:3, b:4", {"a", "b"}) == {"a": 3, "b": 4}

    def test_a_negative_count_is_rejected(self):
        from heldtospec.cli.generate import _parse_row_counts

        with pytest.raises(ValueError, match="negative"):
            _parse_row_counts("a:-1", {"a"})


class TestExitCodes:
    def test_an_invalid_config_is_reported(self, tmp_path, capsys):
        from heldtospec.cli.generate import handle_generate_command

        bad = tmp_path / "bad.yaml"
        bad.write_text("sources:\n  - name: d\n    bogus_field: 1\n", encoding="utf-8")
        assert handle_generate_command(_args(bad, tmp_path)) != ExitCode.SUCCESS
        assert "Error loading config" in capsys.readouterr().out

    def test_generating_nothing_is_not_success(self, tmp_path, capsys):
        """A config with no determinable columns made an empty dir and exited 0."""
        from heldtospec.cli.generate import handle_generate_command

        cfg = tmp_path / "nocols.yaml"
        cfg.write_text(
            "sources:\n"
            "  - name: d\n"
            "    files:\n"
            "      - alias: main\n"
            "        path: d.csv\n"
            "validate: []\n",
            encoding="utf-8",
        )
        assert handle_generate_command(_args(cfg, tmp_path)) != ExitCode.SUCCESS
        assert "nothing was generated" in capsys.readouterr().out

    def test_a_real_generation_still_succeeds(self, generatable, tmp_path):
        """The risk of these checks is failing runs that were fine."""
        from heldtospec.cli.generate import handle_generate_command

        out = tmp_path / "out"
        assert (
            handle_generate_command(_args(generatable, tmp_path, output=out))
            == ExitCode.SUCCESS
        )
        written = list(out.glob("*.csv"))
        assert written, "no file was written"
        assert len(written[0].read_text(encoding="utf-8").splitlines()) == 11  # +header

    def test_preview_succeeds_without_writing(self, generatable, tmp_path, capsys):
        from heldtospec.cli.generate import handle_generate_command

        out = tmp_path / "unused"
        result = handle_generate_command(
            _args(generatable, tmp_path, output=out, preview=True)
        )
        assert result == ExitCode.SUCCESS
        assert not out.exists()


class TestAContradictoryColumnIsReportedNotRaised:
    """`handle_generate_command` formats the config-loading error and the
    `--rows` error, then called `generator.generate()` unguarded.

    At HEAD a `unique` column over a two-value set failed two different ways
    depending on the column's inferred type, and neither was an error message:

      * inferred STRING - the string strategy ignored `unique` outright, so the
        run wrote a file full of duplicates and exited 0.
      * inferred FLOAT (add `column_mean`) - the numeric strategy raised, and
        the unguarded call turned it into a traceback with the message the
        strategy had carefully written buried at the bottom.

    Both now print `Error: <reason>` and return CONFIG_ERROR.
    """

    def _contradictory(self, tmp_path):
        cfg = tmp_path / "bad.yaml"
        cfg.write_text(
            "sources:\n"
            "  - name: d\n"
            "    files:\n"
            "      - alias: main\n"
            "        path: d.csv\n"
            "        cols: [code]\n"
            "validate:\n"
            "  - name: t\n"
            "    dataset: d\n"
            "    scope: each_column\n"
            "    columns:\n"
            "      code:\n"
            "        - column_uniqueness_percentage\n"
            "        - name: allowed_values\n"
            "          parameters: {values: [a, b]}\n",
            encoding="utf-8",
        )
        return cfg

    def test_it_returns_a_config_error_code(self, tmp_path):
        from heldtospec.cli.generate import handle_generate_command

        result = handle_generate_command(_args(self._contradictory(tmp_path), tmp_path))
        assert result == ExitCode.CONFIG_ERROR

    def test_it_prints_the_reason(self, tmp_path, capsys):
        from heldtospec.cli.generate import handle_generate_command

        handle_generate_command(_args(self._contradictory(tmp_path), tmp_path))
        out = capsys.readouterr().out
        assert "unique" in out
        assert "Traceback" not in out

    def _numeric_contradiction(self, tmp_path):
        """The same contradiction on a column the planner types as numeric."""
        cfg = tmp_path / "bad_numeric.yaml"
        cfg.write_text(
            "sources:\n"
            "  - name: d\n"
            "    files:\n"
            "      - alias: main\n"
            "        path: d.csv\n"
            "        cols: [code]\n"
            "validate:\n"
            "  - name: t\n"
            "    dataset: d\n"
            "    scope: each_column\n"
            "    columns:\n"
            "      code:\n"
            "        - column_uniqueness_percentage\n"
            "        - column_mean\n"
            "        - name: allowed_values\n"
            "          parameters: {values: [1, 2]}\n",
            encoding="utf-8",
        )
        return cfg

    def test_the_numeric_path_is_reported_too(self, tmp_path, capsys):
        """This is the one that used to raise rather than return."""
        from heldtospec.cli.generate import handle_generate_command

        result = handle_generate_command(
            _args(self._numeric_contradiction(tmp_path), tmp_path)
        )
        assert result == ExitCode.CONFIG_ERROR
        assert "Cannot generate" in capsys.readouterr().out

    def test_it_writes_nothing(self, tmp_path):
        from heldtospec.cli.generate import handle_generate_command

        out = tmp_path / "out"
        handle_generate_command(
            _args(self._contradictory(tmp_path), tmp_path, output=out)
        )
        assert not out.exists() or not list(out.glob("*"))
