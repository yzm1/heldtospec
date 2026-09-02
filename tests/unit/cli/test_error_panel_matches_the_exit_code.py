"""The error panel's title must agree with the exit code the run produces.

`_exit_code_for` was narrowed at some point so that a cancelled run, an
expired timeout, a plugin failure and an unreadable file stop being reported
as CONFIG_ERROR. The panel the user actually reads was not given the same
treatment: both handlers in `cli/main.py` called `format_config_error`
unconditionally, so a missing data file was headed

    ❌ Configuration Error

while the process exited 2, DATA_ERROR. The title contradicted the exit code
for the same failure, and pointed the reader at the wrong file.

The generic "Check your configuration file" went with it. For a missing data
file the message right above it already names the path and the directory
searched, so the hint added nothing.
"""

from __future__ import annotations

import pytest

from heldtospec.cli.errors import presentation_for
from heldtospec.cli.main import _ERROR_EXIT_CODES, _exit_code_for
from heldtospec.errors import (
    ConfigError,
    DataIngestError,
    ExitCode,
    FileNotFoundError_,
    HeldToSpecError,
    OperationCancelledError,
    PluginError,
    TimeoutExpiredError,
)


@pytest.mark.parametrize(
    ("error", "expected_title"),
    [
        (OperationCancelledError("stopped"), "Cancelled"),
        (TimeoutExpiredError("too slow"), "Timeout"),
        (PluginError("bad plugin"), "Plugin Error"),
        (DataIngestError("unreadable"), "Data Source Error"),
        (FileNotFoundError_("File not found: x.csv"), "Data Source Error"),
        (ConfigError("bad key"), "Configuration Error"),
        (HeldToSpecError("something else"), "Configuration Error"),
    ],
)
def test_each_error_kind_gets_its_own_title(error, expected_title):
    title, _ = presentation_for(error)
    assert title == expected_title


def test_a_data_error_is_not_called_a_configuration_error():
    """The specific contradiction this fixes: exit code 2, panel saying the
    config is at fault."""
    error = FileNotFoundError_("File not found: data/sample.csv")
    title, suggestion = presentation_for(error)

    assert _exit_code_for(error) == ExitCode.DATA_ERROR
    assert "Configuration" not in title, title
    assert "configuration file" not in suggestion, suggestion


def test_every_classified_error_type_has_a_presentation():
    """The two tables must stay in step. A code added to `_ERROR_EXIT_CODES`
    without a matching presentation silently falls back to "Configuration
    Error", recreating the bug for the new type."""
    for error_type, _code in _ERROR_EXIT_CODES:
        instance = error_type("probe")
        title, suggestion = presentation_for(instance)
        assert title != "Configuration Error", (
            f"{error_type.__name__} exits with a non-config code but is still "
            "presented as a configuration error"
        )
        assert suggestion != "Check your configuration file", error_type.__name__


def test_the_fallback_is_still_the_configuration_error():
    """Anything unclassified keeps the previous behaviour, so this only ever
    narrows a wrong answer into a right one."""
    title, suggestion = presentation_for(HeldToSpecError("unclassified"))
    assert (title, suggestion) == (
        "Configuration Error",
        "Check your configuration file",
    )


def test_every_suggestion_is_actionable():
    """A hint that only restates the error is noise. Each one must name a
    thing to do."""
    for error_type, _code in _ERROR_EXIT_CODES:
        _, suggestion = presentation_for(error_type("probe"))
        assert suggestion.endswith("."), suggestion
        assert len(suggestion.split()) >= 4, suggestion
