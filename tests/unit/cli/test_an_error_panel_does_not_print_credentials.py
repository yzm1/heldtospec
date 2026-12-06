"""An error panel is printed, not logged, so the log filter never sees it.

A failed load of `https://user:pass@host/data.csv` put the password on stderr
three times: in the panel's message, where the underlying HTTP error quotes
the URL, and again where the retry wrapper quotes it. `--redact-secrets` is the
default and SECURITY.md promises exception text is covered, but redaction was
attached only to logging handlers. These tests pin the console path.
"""

import io

import pytest
from rich.console import Console

from heldtospec.cli import errors as cli_errors
from heldtospec.cli.errors import (
    HeldToSpecUserError,
    print_error,
    redact_for_display,
    set_display_redaction,
)

PASSWORD = "PANELLEAK789"
URL = f"https://alice:{PASSWORD}@files.internal/exports/orders.csv"


@pytest.fixture
def captured(monkeypatch):
    # Narrow on purpose: Rich wraps inside a panel, and redaction has to
    # survive a URL being split across lines.
    buffer = io.StringIO()
    monkeypatch.setattr(
        cli_errors, "console", Console(file=buffer, width=40, color_system=None)
    )
    yield buffer
    set_display_redaction(True)


def test_the_message_location_and_suggestion_are_redacted(captured):
    print_error(
        HeldToSpecUserError(
            title="Data Error",
            message=f"Unexpected error loading {URL}",
            location=f"Source: {URL}",
            suggestion=f"Check that {URL} is reachable",
        )
    )
    flat = "".join(captured.getvalue().split())

    assert PASSWORD not in flat
    assert "alice:[REDACTED]@" in flat


def test_a_bare_exception_is_redacted(captured):
    print_error(OSError(f"connection refused (path: {URL})"))

    assert PASSWORD not in "".join(captured.getvalue().split())


def test_no_redact_secrets_still_shows_the_value(captured):
    """The opt-out is documented for debugging; it has to keep working."""
    set_display_redaction(False)
    print_error(f"loading {URL}")

    assert PASSWORD in "".join(captured.getvalue().split())


def test_the_helper_keeps_what_identifies_the_source():
    assert redact_for_display(URL) == (
        "https://alice:[REDACTED]@files.internal/exports/orders.csv"
    )
