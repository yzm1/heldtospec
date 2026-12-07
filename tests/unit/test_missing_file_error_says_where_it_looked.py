"""A missing source file must say where HeldToSpec looked, not just what it wanted.

The message was `File not found: data/orders.csv (alias: 'orders')` and
nothing more, which cannot distinguish the two mistakes that produce it: a
typo in the path, and running from the wrong directory. Relative paths resolve
against the *working directory*, not against the config file that contains
them -- so every orchestration example under `examples/` runs from its own
directory and fails from the repository root, with a message that gave no hint
why.

The config-not-found error already printed an absolute path. This one printed
back the relative string it had been handed.

The explanation lives in `error.guidance`, not in the message. An error
propagating through the loader, the dataset builder and the top-level handler
is logged by each of them, so anything folded into the message is repeated
every time: putting it there first produced 28 lines of stderr stating the
same three-line cause four times. The message says what happened; `guidance`
says what to do, and the CLI shows it once in the error panel.
"""

from __future__ import annotations

import pathlib

import pytest

from heldtospec.config.models import FileSource
from heldtospec.errors import FileNotFoundError_
from heldtospec.ingest.core import _validate_file_source_path


def _missing(path: str) -> FileNotFoundError_:
    with pytest.raises(FileNotFoundError_) as caught:
        _validate_file_source_path(FileSource(alias="orders", path=path))
    return caught.value


def test_a_relative_path_reports_where_it_resolved_to(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    error = _missing("data/orders.csv")

    assert str(pathlib.Path("data/orders.csv")) in error.message
    assert str((tmp_path / "data" / "orders.csv").resolve()) in error.guidance


def test_a_relative_path_explains_the_resolution_rule(tmp_path, monkeypatch):
    """Naming the directory is what turns 'not found' into something the reader
    can act on: it is the difference between a typo and a wrong `cd`."""
    monkeypatch.chdir(tmp_path)
    guidance = _missing("data/orders.csv").guidance

    assert "working directory" in guidance
    assert "not the config file" in guidance
    assert str(tmp_path.resolve()) in guidance, guidance


def test_an_absolute_path_does_not_claim_a_working_directory(tmp_path):
    """The rule does not apply, so stating it would be actively misleading."""
    absolute = tmp_path / "nowhere" / "orders.csv"
    guidance = _missing(str(absolute)).guidance

    assert "working directory" not in guidance
    assert "Looked in" not in guidance, (
        "resolution changed nothing here; the line is noise:\n" + guidance
    )


def test_an_absolute_path_with_a_parent_segment_still_reports_the_resolution(
    tmp_path,
):
    """Resolution does change the path here, so the reader needs to see it."""
    guidance = _missing(str(tmp_path / "a" / ".." / "orders.csv")).guidance

    assert "Looked in" in guidance
    assert str((tmp_path / "orders.csv").resolve()) in guidance, guidance


def test_the_alias_is_still_named(tmp_path, monkeypatch):
    """Which source failed matters when a config declares several."""
    monkeypatch.chdir(tmp_path)
    assert "alias: 'orders'" in _missing("data/orders.csv").message


def test_the_shipped_orchestration_examples_really_do_depend_on_this(tmp_path):
    """The premise, asserted rather than described.

    If these examples ever switch to config-relative paths, the explanation in
    the error message becomes wrong and this test is what says so.
    """
    root = pathlib.Path(__file__).resolve().parents[2]
    configs = sorted(root.glob("examples/orchestration/*/config/*.yaml"))
    assert configs, "no orchestration examples found; the premise cannot be checked"

    relative_paths = [
        line.strip()
        for config in configs
        for line in config.read_text().splitlines()
        if line.strip().startswith("path:") and not line.strip().endswith(("/", ":"))
    ]
    assert relative_paths, configs
    assert all(
        not part.split("path:")[1].strip().startswith("/") for part in relative_paths
    ), (
        "an orchestration example now uses an absolute path; revisit the "
        f"working-directory explanation: {relative_paths}"
    )


def test_the_message_itself_stays_one_line(tmp_path, monkeypatch):
    """The reason `guidance` exists.

    Three layers log this exception as it propagates. A multi-line message is
    repeated in full by each of them, which is how one missing file came to
    produce 28 lines of stderr.
    """
    monkeypatch.chdir(tmp_path)
    error = _missing("data/orders.csv")

    assert "\n" not in error.message, error.message
    assert error.guidance, "the explanation must still exist, just not inline"


def test_the_cli_panel_shows_the_guidance(tmp_path, monkeypatch):
    """Relocating the text must not amount to deleting it."""
    from heldtospec.cli.errors import presentation_for

    monkeypatch.chdir(tmp_path)
    error = _missing("data/orders.csv")
    title, suggestion = presentation_for(error)

    assert title == "Data Source Error"
    assert suggestion == error.guidance
