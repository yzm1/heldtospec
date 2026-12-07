"""`load_configs_from_paths` should not leak internals on a bad argument.

It is exported from `heldtospec.cli.__all__` and annotated `list[Path]`. Two
ordinary mistakes both surfaced as the same unhelpful error, raised deep
inside `config/loader.py` and naming neither the argument nor a file::

    AttributeError: 'str' object has no attribute 'resolve'

- passing string paths rather than `Path` objects;
- passing a bare path instead of a list. `str` is iterable, so it was walked
  character by character and the first character produced that same error.
"""

import pytest

from heldtospec.cli import load_configs_from_paths
from heldtospec.errors import ConfigError


@pytest.fixture
def config_file(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("sources: []\nvalidate: []\n", encoding="utf-8")
    return path


def test_list_of_paths(config_file):
    assert load_configs_from_paths([config_file]) is not None


def test_list_of_strings(config_file):
    """Strings are the obvious thing to pass, and Path() is idempotent."""
    assert load_configs_from_paths([str(config_file)]) is not None


def test_any_iterable(config_file):
    assert load_configs_from_paths(iter([config_file])) is not None


@pytest.mark.parametrize("as_str", [True, False])
def test_a_bare_path_is_rejected_clearly(config_file, as_str):
    arg = str(config_file) if as_str else config_file
    with pytest.raises(ConfigError) as exc:
        load_configs_from_paths(arg)

    message = str(exc.value)
    assert "list of paths" in message
    assert "heldtospec" not in message.lower() or "resolve" not in message
    # Shown as written in code: a str repr doubles Windows backslashes, and a
    # Path repr is WindowsPath('C:/...') with forward slashes.
    assert repr(arg) in message, "the message should show what was passed"


def test_bare_string_is_not_walked_character_by_character(config_file):
    """The specific silent failure: 'c.yaml' iterating into 'c', '.', 'y'..."""
    with pytest.raises(ConfigError) as exc:
        load_configs_from_paths(str(config_file))
    assert "no attribute 'resolve'" not in str(exc.value)


def test_empty_list_still_reports_that(tmp_path):
    with pytest.raises(ConfigError, match="No configuration file paths"):
        load_configs_from_paths([])


def test_missing_file_still_reports_the_path(tmp_path):
    """Real errors must still get through unchanged."""
    with pytest.raises(ConfigError) as exc:
        load_configs_from_paths([tmp_path / "nope.yaml"])
    assert "nope.yaml" in str(exc.value)
