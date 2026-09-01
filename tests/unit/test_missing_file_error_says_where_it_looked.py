"""A missing source file must say where Lydite looked, not just what it wanted.

The message was `File not found: data/orders.csv (alias: 'orders')` and
nothing more, which cannot distinguish the two mistakes that produce it: a
typo in the path, and running from the wrong directory. Relative paths resolve
against the *working directory*, not against the config file that contains
them -- so every orchestration example under `examples/` runs from its own
directory and fails from the repository root, with a message that gave no hint
why.

The config-not-found error already printed an absolute path. This one printed
back the relative string it had been handed.
"""

from __future__ import annotations

import pathlib

import pytest

from lydite.config.models import FileSource
from lydite.errors import FileNotFoundError_
from lydite.ingest.core import _validate_file_source_path


def _missing(path: str) -> str:
    with pytest.raises(FileNotFoundError_) as caught:
        _validate_file_source_path(FileSource(alias="orders", path=path))
    return str(caught.value)


def test_a_relative_path_reports_where_it_resolved_to(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    message = _missing("data/orders.csv")

    assert "data/orders.csv" in message
    assert str((tmp_path / "data" / "orders.csv").resolve()) in message, message


def test_a_relative_path_explains_the_resolution_rule(tmp_path, monkeypatch):
    """Naming the directory is what turns 'not found' into something the reader
    can act on: it is the difference between a typo and a wrong `cd`."""
    monkeypatch.chdir(tmp_path)
    message = _missing("data/orders.csv")

    assert "working directory" in message
    assert "not the config file" in message
    assert str(tmp_path.resolve()) in message, message


def test_an_absolute_path_does_not_claim_a_working_directory(tmp_path):
    """The rule does not apply, so stating it would be actively misleading."""
    absolute = tmp_path / "nowhere" / "orders.csv"
    message = _missing(str(absolute))

    assert "working directory" not in message
    assert "Looked in" not in message, (
        "resolution changed nothing here; the line is noise:\n" + message
    )


def test_an_absolute_path_with_a_parent_segment_still_reports_the_resolution(
    tmp_path,
):
    """Resolution does change the path here, so the reader needs to see it."""
    message = _missing(str(tmp_path / "a" / ".." / "orders.csv"))

    assert "Looked in" in message
    assert str((tmp_path / "orders.csv").resolve()) in message, message


def test_the_alias_is_still_named(tmp_path, monkeypatch):
    """Which source failed matters when a config declares several."""
    monkeypatch.chdir(tmp_path)
    assert "alias: 'orders'" in _missing("data/orders.csv")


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
