"""`--out` is documented as an output file path. All seven formats must use it.

Six did. `--format table` - the default - printed to the terminal, wrote
nothing, and exited 0, so `heldtospec -c c.yaml --out report.txt` produced a green
build and no artifact. `cli/output.py` was passing the path to the plugin all
along; the plugin dropped it.

The saved table is rendered without colour and to a fixed width, because a file
has no terminal to ask: ANSI escapes and a width borrowed from whatever
happened to run the command are not what belongs in a saved report.
"""

import subprocess
import sys
from pathlib import Path

import polars as pl
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

FORMATS = ["table", "markdown", "json", "csv", "parquet", "yaml", "junit"]

CONFIG = """version: '0.2'
sources: [{alias_block}]
validate: [{{name: t, dataset: m, scope: table, checks: [row_count]}}]
""".format(alias_block="{name: m, files: [{alias: m, path: d.csv}]}")


@pytest.fixture
def workspace(tmp_path):
    pl.DataFrame({"a": [1, 2, 3]}).write_csv(tmp_path / "d.csv")
    (tmp_path / "c.yaml").write_text(CONFIG)
    return tmp_path


def _run(workspace, *extra: str):
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", "c.yaml", *extra],
        cwd=workspace,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("fmt", FORMATS)
def test_the_format_writes_a_non_empty_file(fmt, workspace):
    out = workspace / f"report.{fmt}"
    completed = _run(workspace, "--format", fmt, "--out", str(out))

    assert completed.returncode == 0, (completed.stdout + completed.stderr)[-800:]
    assert out.exists(), f"--format {fmt} --out wrote no file"
    assert out.stat().st_size > 0, f"--format {fmt} --out wrote an empty file"


def test_the_saved_table_is_plain_text(workspace):
    """A report with terminal escapes in it is not a report."""
    out = workspace / "report.txt"
    _run(workspace, "--format", "table", "--out", str(out))
    content = out.read_text(encoding="utf-8")

    assert "\x1b[" not in content, "ANSI escape sequences reached the file"
    assert "row_count" in content, "the metric name was truncated out of the file"


def test_omitting_out_still_prints_to_the_console(workspace):
    """Guard: writing to a file must not have removed the default behaviour."""
    completed = _run(workspace, "--format", "table")
    assert "Validation Results" in completed.stdout + completed.stderr
    assert not list(workspace.glob("report.*")), "a file was written without --out"


def test_the_formats_checked_are_the_ones_offered(workspace):
    """The list above must match what the CLI advertises, or a format added
    later goes untested."""
    helptext = _run(workspace, "--help").stdout
    advertised = helptext.split("--format")[1].split("}")[0]
    for fmt in FORMATS:
        assert fmt in advertised, f"{fmt} is tested but no longer offered"
    for offered in advertised.replace("{", "").split(","):
        name = offered.strip()
        if name:
            assert name in FORMATS, f"{name} is offered but not tested here"
