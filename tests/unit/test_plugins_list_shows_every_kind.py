"""`plugins list` must show every plugin kind it renders, or it misleads.

Four of the six groups, not all six. The tests below check metrics, loaders,
outputs and scopes against the registries behind them; `heldtospec.hooks` and
`heldtospec.ingest` have no section here and no filter flag, and appear only in
`plugins entrypoints`. That gap is covered by
`test_plugins_list_declares_what_it_omits`, which asserts the command says so
rather than leaving a user unable to tell "not rendered" from "not installed".

The original title of this file claimed every kind while its own last test is
named `test_the_default_listing_still_shows_all_four`, which is the accurate
number.

The command describes itself as listing "all registered HeldToSpec plugins from
entry points and built-in registries", and showed metrics, file loaders and
output targets. Scopes were absent - no section, no `--scopes` flag - though
`heldtospec.scopes` is one of the six plugin entry-point groups and `register_scope`
is public API. Someone who wrote a custom scope had no way to ask whether it had
registered, which is the same gap that once hid `.json` and `.yaml` from the
loader list.

Each section is checked against the registry behind it rather than a expected
list written here, so a scope, output or extension added later shows up or the
test fails.
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run(*flags: str) -> str:
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "plugins", "list", *flags],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr[-1500:]
    return completed.stdout


@pytest.fixture(scope="module")
def full_listing() -> str:
    return _run()


def _rendered(text: str, name: str) -> bool:
    """Rich wraps a cell wider than its column, so a long name is split across
    lines. Matching the head of the name avoids reporting a wrapped row as
    missing - which an earlier version of this check did. The column rule is
    "|" where Rich falls back to ASCII, as on a Windows pipe in cp1252."""
    head = name[:24]
    return re.search(rf"[│|] {re.escape(head)}", text) is not None


def test_every_registered_scope_is_listed(full_listing):
    from heldtospec.scopes.strategies import ALL_SCOPES

    missing = sorted(s for s in ALL_SCOPES if not _rendered(full_listing, s))
    assert missing == [], f"scopes registered but not listed: {missing}"


def test_every_registered_output_is_listed(full_listing):
    from heldtospec.output import output_registry

    missing = sorted(
        o for o in output_registry.list_available() if not _rendered(full_listing, o)
    )
    assert missing == [], f"outputs registered but not listed: {missing}"


def test_every_supported_extension_is_listed(full_listing):
    from heldtospec.ingest import list_supported_extensions

    missing = sorted(
        e for e in list_supported_extensions() if not _rendered(full_listing, e)
    )
    assert missing == [], f"extensions supported but not listed: {missing}"


def test_the_scopes_filter_shows_scopes_and_not_the_rest():
    """A `--scopes` flag that ignored its own filter would still pass the
    section tests above."""
    only_scopes = _run("--scopes")
    assert "Registered Scopes" in only_scopes
    assert "Registered Metrics" not in only_scopes
    assert "Registered Output Targets" not in only_scopes


def test_the_default_listing_still_shows_all_four(full_listing):
    for section in (
        "Registered Metrics",
        "Registered File Loaders",
        "Registered Output Targets",
        "Registered Scopes",
    ):
        assert section in full_listing, f"{section} missing from the default listing"
