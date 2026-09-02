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

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.errors import ConfigError
from heldtospec.output import output_registry
from heldtospec.output.base import resolve_file_mode

#: Outputs that do not write a local file: they post somewhere, or print.
NON_FILE_OUTPUTS = {"email", "slack", "teams", "webhook", "s3"}

#: The config key each output reads for its destination, where it is not
#: `path`. `prometheus` also accepts `path`, so it needs no entry.
EXTRA_CONFIG = {
    "prometheus": {},
}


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


def test_no_file_mode_means_no_opinion():
    assert resolve_file_mode({}) is None
    assert resolve_file_mode({"file_mode": None}) is None
