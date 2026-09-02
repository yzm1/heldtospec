"""Every file loader must classify the same bad input the same way.

Eight ingest plugins load a file into a frame. They should not disagree about
what kind of problem an empty file is, but they did:

    csv, parquet, json, xml  ->  exit 2  (DATA_ERROR)
    yaml, toml               ->  exit 1  (CONFIG_ERROR)

`read_yaml` and `read_toml` returned an empty `DataFrame` for a file with no
content. A frame with no columns flows on and fails later as "Task 't' column
filters resolve to no columns" - which reports an empty *data file* as a broken
*config*. Exit 1 and exit 2 send different people to investigate, which is the
same cost finding 439 records for the timeout that reported itself as a
configuration error.

Found by asymmetry, the technique finding 463 arrived at: eight things that
should behave alike, given one input, and the two that answered differently were
the finding. Missing files were swept the same way and were already uniform -
all six formats exit 2 with the identical message, which is finding 410's fix
holding.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Formats a user configures by path, with a valid document for each.
FORMATS = {
    "csv": "a,b\n1,3\n2,4\n",
    "json": '[{"a": 1, "b": 3}, {"a": 2, "b": 4}]',
    "yaml": "- {a: 1, b: 3}\n- {a: 2, b: 4}\n",
    "toml": "[[rows]]\na = 1\nb = 3\n",
    "xml": "<rows><row><a>1</a><b>3</b></row></rows>",
}


def _run(tmp_path, data_path):
    config = tmp_path / "c.yaml"
    config.write_text(
        f"sources: [{{name: s, files: [{{alias: a, path: {data_path}}}]}}]\n"
        "validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]\n",
        encoding="utf-8",
    )
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return completed.returncode, completed.stdout + completed.stderr


@pytest.mark.parametrize("extension", sorted(FORMATS))
def test_an_empty_file_is_a_data_error(extension, tmp_path):
    """Not a config error. The config is fine; the file is empty."""
    data = tmp_path / f"empty.{extension}"
    data.write_text("", encoding="utf-8")

    exit_code, _ = _run(tmp_path, data)
    assert exit_code == 2, (
        f"an empty .{extension} exited {exit_code}; 1 means the user's config "
        "was blamed for an empty data file"
    )


@pytest.mark.parametrize("extension", sorted(FORMATS))
def test_a_missing_file_is_a_data_error(extension, tmp_path):
    """Uniform before this change; pinned so it stays that way."""
    exit_code, output = _run(tmp_path, tmp_path / f"absent.{extension}")
    assert exit_code == 2
    assert "not found" in output.lower()


@pytest.mark.parametrize("extension", sorted(FORMATS))
def test_a_valid_file_still_loads(extension, tmp_path):
    """The guard against over-correction, and the reason the empty case is not
    simply "raise on anything falsy": a real document must still load."""
    data = tmp_path / f"good.{extension}"
    data.write_text(FORMATS[extension], encoding="utf-8")

    exit_code, output = _run(tmp_path, data)
    assert exit_code == 0, output[-1500:]


def test_the_sweep_covers_the_loaders_that_exist():
    """Derived from the registry rather than from the list above, so a new file
    plugin is noticed here instead of being silently untested - the lesson of
    findings 449 and 462."""
    from heldtospec.ingest import registry

    handled = set()
    for plugin in registry._plugins:
        for extension in getattr(plugin, "extensions", ()) or ():
            handled.add(extension.lstrip("."))

    # Formats this file does not exercise, each for a stated reason.
    excused = {
        "parquet": "binary; an empty file is covered by the csv/json cases",
        "yml": "alias of yaml",
        "db": "sqlite, not a plain document",
        "sqlite": "sqlite, not a plain document",
        "sqlite3": "sqlite, not a plain document",
        "duckdb": "duckdb, not a plain document",
        "ddb": "duckdb, not a plain document",
        "tsv": "delimited, same reader as csv",
        "txt": "delimited, same reader as csv",
        "ndjson": "same reader as json",
        "jsonl": "same reader as json",
        "xlsx": "binary spreadsheet",
        "xls": "binary spreadsheet",
    }
    uncovered = handled - set(FORMATS) - set(excused)
    assert not uncovered, (
        f"file formats with no bad-input test and no stated reason: {sorted(uncovered)}"
    )
