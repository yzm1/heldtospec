"""What `validate()` does with `outputs:` must be documented, because it is
different from the CLI and silent about it.

The same config that writes `results.json` under `heldtospec -c` writes nothing
through `heldtospec.api.validate()`, and `action_outcomes` comes back empty. There
was no warning, no mention in `validate()`'s docstring, and no mention in
`docs/LIBRARY_USAGE.md` - someone embedding HeldToSpec configured an output and got
none.

This pins the behaviour *and* the documentation of it. If the behaviour ever
changes, the assertion here fails and the docs have to change with it, which is
the pairing that stops one drifting from the other.
"""

import pathlib

import polars as pl
import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

CONFIG = """version: '0.2'
sources: [{name: m, files: [{alias: m, path: d.csv}]}]
validate: [{name: t, dataset: m, scope: table, checks: [row_count]}]
outputs:
  - type: json
    path: written_by_the_library.json
"""


@pytest.fixture
def configured_run(tmp_path, monkeypatch):
    pl.DataFrame({"a": [1, 2]}).write_csv(tmp_path / "d.csv")
    (tmp_path / "c.yaml").write_text(CONFIG)
    monkeypatch.chdir(tmp_path)

    from heldtospec.api import validate

    return tmp_path, validate("c.yaml")


def test_the_run_itself_succeeds(configured_run):
    """Guard: the assertions below must not pass because the run failed."""
    _, result = configured_run
    assert result.passed
    assert len(result.results) >= 1


def test_no_output_file_is_written(configured_run):
    tmp_path, _ = configured_run
    assert not (tmp_path / "written_by_the_library.json").exists()


def test_no_action_is_recorded(configured_run):
    _, result = configured_run
    assert list(result.action_outcomes or []) == []


def test_the_config_is_still_available_to_dispatch_from(configured_run):
    """The documented workaround depends on this, so it is part of the contract."""
    _, result = configured_run
    assert result.config is not None
    assert [entry["type"] for entry in result.config.outputs] == ["json"]


def test_the_docstring_says_so():
    from heldtospec.api import validate

    doc = " ".join((validate.__doc__ or "").split())
    assert "outputs:" in doc and "not** be executed" not in doc
    assert "is the CLI" in doc or "CLI's job" in doc, doc[:300]


def test_the_library_guide_says_so():
    guide = (REPO_ROOT / "docs" / "LIBRARY_USAGE.md").read_text()
    assert "outputs:" in guide
    assert "output_registry" in guide, (
        "the guide states the behaviour but not how to dispatch outputs anyway"
    )
