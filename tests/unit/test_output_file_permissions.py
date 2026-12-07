"""`file_mode` must be honoured by every output that writes a file.

Results are written 0644 by default, which is the process umask and what
nearly every tool does. That default is right for the common case -- a report
a CI job hands to another user -- and wrong for a violation list, which
quotes the offending values straight out of the data. On a shared machine
those rows are readable by every account on it.

So the tightening is opt-in. The risk with an opt-in security control is that
it silently does not apply somewhere: `prometheus` wrote its file through a
different code path and ignored the option entirely until this test was
written. A `file_mode: "0600"` that leaves one format at 0644 is worse than
no option at all, because the author believes it worked.

The test therefore enumerates the registry rather than listing formats by
hand, so an output added later either honours the option or fails here.
"""

import os
import stat
import sys
from types import SimpleNamespace

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.errors import ConfigError
from heldtospec.output import base as output_base
from heldtospec.output import output_registry
from heldtospec.output.base import resolve_file_mode

#: Outputs that do not write a local file: they post somewhere, or print.
NON_FILE_OUTPUTS = {"email", "slack", "teams", "webhook", "s3"}

#: The config key each output reads for its destination, where it is not
#: `path`. `prometheus` also accepts `path`, so it needs no entry.
EXTRA_CONFIG = {
    "prometheus": {},
}


#: Windows has no POSIX modes, so `resolve_file_mode` refuses there; see
#: `test_windows_refuses_a_mode_it_cannot_apply`.
POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32", reason="file_mode is refused on Windows"
)


@pytest.fixture(autouse=True)
def _parse_as_posix(request, monkeypatch):
    """Run the parsing tests on every machine, Windows included.

    The tests that write a file and read its mode back are `POSIX_ONLY`.
    """
    if request.node.get_closest_marker("skipif") is None:
        monkeypatch.setattr(output_base, "sys", SimpleNamespace(platform="linux"))


def _result() -> ValidationResult:
    return ValidationResult(
        results=pl.DataFrame(
            {
                "task_name": ["t"],
                "metric": ["row_count"],
                "column": [None],
                "value": [3.0],
            }
        )
    )


def _file_writing_outputs() -> list[str]:
    names = sorted(set(output_registry.list_available()) - NON_FILE_OUTPUTS)
    assert names, "registry produced no file-writing outputs; the filter is wrong"
    return names


@POSIX_ONLY
@pytest.mark.parametrize("name", _file_writing_outputs())
def test_every_file_writing_output_honours_file_mode(name, tmp_path):
    target = tmp_path / f"{name}.out"
    config = {"path": str(target), "file_mode": "0600", **EXTRA_CONFIG.get(name, {})}

    output_registry.get(name)().write(_result(), config)

    written = target if target.exists() else tmp_path / f"{name}.out.gz"
    assert written.exists(), f"{name} wrote no file to {target}"
    mode = stat.S_IMODE(written.stat().st_mode)
    assert mode == 0o600, f"{name} wrote {written.name} as {oct(mode)}, not 0o600"
    assert not mode & stat.S_IROTH, f"{name} left the file world-readable"


@pytest.mark.parametrize("name", _file_writing_outputs())
def test_the_default_is_left_to_the_umask(name, tmp_path):
    """No `file_mode` must mean no chmod, not a silent default of our own."""
    target = tmp_path / f"{name}.out"
    output_registry.get(name)().write(
        _result(), {"path": str(target), **EXTRA_CONFIG.get(name, {})}
    )

    written = target if target.exists() else tmp_path / f"{name}.out.gz"
    expected = 0o666 & ~_process_umask()
    assert stat.S_IMODE(written.stat().st_mode) == expected


def _process_umask() -> int:
    current = os.umask(0o022)
    os.umask(current)
    return current


@POSIX_ONLY
def test_an_existing_world_readable_file_is_tightened(tmp_path):
    """A second run over yesterday's results must not leave them exposed.

    Applying the mode only at creation would skip a file that already exists,
    which is precisely the file most likely to be sitting there world-readable
    from before the option was added.
    """
    target = tmp_path / "results.json"
    target.write_text("{}")
    os.chmod(target, 0o644)

    output_registry.get("json")().write(
        _result(), {"path": str(target), "file_mode": "0600"}
    )

    assert stat.S_IMODE(target.stat().st_mode) == 0o600


@POSIX_ONLY
def test_the_content_never_lands_in_a_loose_file_first(tmp_path):
    """The file is created restricted, then written -- not written then chmod-ed.

    Doing it the other way leaves a window where the results are on disk under
    the umask, and that window is the whole of what this option guards.
    """
    target = tmp_path / "results.json"
    modes_seen = []

    real_write_text = type(target).write_text

    def spy(self, *args, **kwargs):
        if self == target:
            modes_seen.append(stat.S_IMODE(self.stat().st_mode))
        return real_write_text(self, *args, **kwargs)

    from unittest.mock import patch

    with patch.object(type(target), "write_text", spy):
        output_registry.get("json")().write(
            _result(), {"path": str(target), "file_mode": "0600"}
        )

    assert modes_seen == [0o600], (
        f"file existed as {[oct(m) for m in modes_seen]} when the content was "
        "written; it must already be restricted"
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [("0600", 0o600), ("600", 0o600), ("0640", 0o640), (0o600, 0o600)],
)
def test_file_mode_accepts_octal_strings_and_ints(value, expected):
    assert resolve_file_mode({"file_mode": value}) == expected


@pytest.mark.parametrize("value", ["rw-------", "0999", "", True, 0o10000, object()])
def test_an_unparseable_file_mode_is_refused(value):
    """A security option that fails open is worse than no option.

    Falling back to the umask on a value the author got wrong would write the
    file exactly as exposed as it was before, under a config that says
    otherwise.
    """
    with pytest.raises(ConfigError):
        resolve_file_mode({"file_mode": value})


@pytest.mark.parametrize(
    ("value", "expected"),
    [("0000", 0o0000), ("7777", 0o7777), (0, 0o0000), (0o7777, 0o7777)],
    ids=["no bits as text", "every bit as text", "no bits as int", "every bit as int"],
)
def test_the_ends_of_the_permitted_range_are_inside_it(value, expected):
    """`0o0000` and `0o7777` are the range, not the first values outside it.

    Both edges are legitimate. `0000` is a file nobody may read, which is a
    real thing to ask for when the next step chowns it; `7777` is every
    permission bit including setuid and sticky, which is unwise and is the
    author's business rather than ours to forbid. Narrowing the comparison at
    either end refuses a mode the documentation accepts -- and it fails a run
    that had asked for *more* restriction than the default, which is the worst
    direction for this option to break in.
    """
    assert resolve_file_mode({"file_mode": value}) == expected


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("10000", "one past the top, as text"),
        (0o10000, "one past the top, as an int"),
        (-1, "below the bottom"),
    ],
)
def test_one_step_outside_the_range_is_refused(value, reason: str):
    """Non-vacuity for the edges above: the check still fires, one step out."""
    with pytest.raises(ConfigError, match="outside"):
        resolve_file_mode({"file_mode": value})


def test_the_range_message_names_the_bounds():
    """A reader who wrote `file_mode: "0900"` needs to know what is allowed,
    not merely that theirs is not."""
    with pytest.raises(ConfigError) as raised:
        resolve_file_mode({"file_mode": 0o10000})

    assert "0o0000" in str(raised.value)
    assert "0o7777" in str(raised.value)


def test_no_file_mode_means_no_opinion():
    assert resolve_file_mode({}) is None
    assert resolve_file_mode({"file_mode": None}) is None


def test_windows_refuses_a_mode_it_cannot_apply(monkeypatch):
    """chmod on Windows only toggles read-only, so "0600" would fail open."""
    monkeypatch.setattr(output_base, "sys", SimpleNamespace(platform="win32"))

    with pytest.raises(ConfigError, match="Windows"):
        resolve_file_mode({"file_mode": "0600"})


def test_without_a_mode_windows_follows_the_default(monkeypatch):
    monkeypatch.setattr(output_base, "sys", SimpleNamespace(platform="win32"))

    assert resolve_file_mode({}) is None
