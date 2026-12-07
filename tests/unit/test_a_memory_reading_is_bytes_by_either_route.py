"""Two routes to the same reading, and the units must agree on both.

`get_current_memory_usage` reads `/proc/self/status` where it can, then
psutil, then `resource.getrusage`. `/proc` and Linux's `getrusage` report
kilobytes and are multiplied by 1024, and `resources.py` measured 84 of 90
with the fallback's multiplication among the survivors. macOS's `getrusage`
reports bytes; multiplying it too made a 500 MB process read as half a
terabyte, which only the first macOS run of this suite showed.

`test_two_memory_functions_two_units` already asserts that this function
answers in bytes -- and it exercises only the `/proc` route, because that is
the one a Linux test machine takes. The fallback is the route taken on macOS,
on a container without `/proc` mounted, and inside a sandbox that hides it.
Nobody running this suite takes it, which is exactly why nothing held it.

Divided instead of multiplied, that path reports about sixty *bytes* for a
process using sixty megabytes. `ManagedDataFrame` and the memory guard read
this to decide whether to reclaim, so the reading being four million times too
small is not a cosmetic error: it is a limit that never trips.

The parsing guard is here for the same reason. `/proc/self/status` writes
`VmRSS:\\t61234 kB`, three fields, and the code accepts two or more so that a
kernel writing it without the unit still parses. Narrowing that to three sends
a shorter line to the fallback silently -- a different reading, from a
different source, with no indication the first was skipped.

**Argued equivalent, and left alive:** `list(value[1:]) if len(value) > 1 else
[]` cannot be told from `>= 1`, because `value[1:]` is already `[]` at both
lengths the guard distinguishes. And `if count > 0` guards a log line that
would otherwise read "Cleaning up 0 resources"; pinning it means asserting
log text, which is the trade `validation/thresholds.py` records for its own.
"""

from __future__ import annotations

import io
import sys
from types import SimpleNamespace
from unittest.mock import patch

import polars as pl
import pytest

from heldtospec import resources

#: Any real process is well above this and well below it after a bad division.
PLAUSIBLE_LOWER = 5_000_000
PLAUSIBLE_UPPER = 50_000_000_000


class TestTheReadingIsBytesWhicheverRouteIsTaken:
    def test_the_proc_route_reports_bytes(self):
        """Guard: the route this machine actually takes."""
        reading = resources.get_current_memory_usage()

        assert PLAUSIBLE_LOWER < reading < PLAUSIBLE_UPPER

    def test_the_fallback_route_reports_bytes_too(self):
        """`getrusage` is the only place that converts its own unit. Nobody
        running this suite on Linux reaches it, so nothing held it."""
        pytest.importorskip("resource")
        reading = resources._peak_rss_from_getrusage()

        assert reading is not None
        assert PLAUSIBLE_LOWER < reading < PLAUSIBLE_UPPER

    def test_the_psutil_route_reports_bytes_too(self):
        pytest.importorskip("psutil")
        reading = resources._rss_from_psutil()

        assert reading is not None
        assert PLAUSIBLE_LOWER < reading < PLAUSIBLE_UPPER

    def test_the_two_routes_agree_to_within_an_order_of_magnitude(self):
        """They measure different things -- current RSS against peak -- so
        they will not be equal. They must be the same *unit*, which is what a
        factor of a million apart would disprove."""
        pytest.importorskip("resource")
        direct = resources.get_current_memory_usage()
        fallback = resources._peak_rss_from_getrusage()

        assert fallback is not None
        assert 0.1 < direct / fallback < 10.0, (direct, fallback)

    @pytest.mark.parametrize(
        ("platform", "expected"), [("linux", 1234 * 1024), ("darwin", 1234)]
    )
    def test_getrusage_is_read_in_each_platforms_unit(
        self, platform, expected, monkeypatch
    ):
        """Kilobytes on Linux, bytes on macOS, checked on any machine."""
        fake = SimpleNamespace(
            RUSAGE_SELF=0, getrusage=lambda _who: SimpleNamespace(ru_maxrss=1234)
        )
        monkeypatch.setitem(sys.modules, "resource", fake)
        monkeypatch.setattr(resources.sys, "platform", platform)

        assert resources._peak_rss_from_getrusage() == expected

    def test_a_division_would_be_visible_at_this_scale(self):
        """Non-vacuity for the bounds above: state what the wrong answer looks
        like, so the window is known to exclude it rather than assumed to."""
        assert PLAUSIBLE_LOWER > 60_000_000 / 1024 / 1024


class TestParsingTheProcLine:
    """`VmRSS:` is written with a unit, and accepted without one."""

    @staticmethod
    def _with_status(text: str) -> int:
        # Pretend the file exists, so the parse is tested off Linux too.
        with (
            patch.object(resources.os.path, "exists", return_value=True),
            patch("builtins.open", lambda *a, **k: io.StringIO(text)),
        ):
            return resources.get_current_memory_usage()

    def test_the_ordinary_three_field_line_is_read(self):
        assert self._with_status("VmRSS:\t61234 kB\n") == 61234 * 1024

    def test_a_line_with_no_unit_is_still_read(self):
        """Two fields rather than three. Narrowing the guard sends this to the
        fallback, which answers from a different source without saying so."""
        assert self._with_status("VmRSS:\t1234\n") == 1234 * 1024

    def test_the_key_is_matched_at_the_start_of_the_line(self):
        """`VmRSS` also appears inside other keys in that file; the reading
        must come from its own line."""
        status = "VmHWM:\t99999 kB\nVmRSS:\t1234 kB\n"

        assert self._with_status(status) == 1234 * 1024

    def test_a_file_with_no_rss_line_falls_through(self):
        """Not zero, and not a crash: the fallback answers instead."""
        reading = self._with_status("VmPeak:\t1 kB\n")

        assert PLAUSIBLE_LOWER < reading < PLAUSIBLE_UPPER


class TestAManagedResourceKeepsTheNameItWasGiven:
    """`name or f"dataframe-{id(self)}"` -- the caller's name wins."""

    def test_a_supplied_name_is_used(self):
        managed = resources.ManagedDataFrame(pl.DataFrame({"a": [1]}), name="orders")

        assert managed.name == "orders"

    def test_without_one_a_name_is_generated(self):
        managed = resources.ManagedDataFrame(pl.DataFrame({"a": [1]}))

        assert managed.name.startswith("dataframe-")

    def test_the_generated_name_is_not_the_supplied_one(self):
        """Non-vacuity: swapping the fallback gives every named resource the
        generated name, and a cleanup log naming `dataframe-140234...` instead
        of `orders` is a log nobody can act on."""
        named = resources.ManagedDataFrame(pl.DataFrame({"a": [1]}), name="orders")
        unnamed = resources.ManagedDataFrame(pl.DataFrame({"a": [1]}))

        assert named.name != unnamed.name
        assert "dataframe-" not in named.name

    def test_the_description_carries_the_same_name(self):
        managed = resources.ManagedDataFrame(pl.DataFrame({"a": [1]}), name="orders")

        assert "orders" in managed.description


class TestAScopeStaysReachableForGlobalCleanup:
    """A thread's scope stack must be registered, or its resources leak.

    `_live_stacks` is not bookkeeping. It is what `cleanup_all` iterates to
    reach resources owned by threads other than the caller's -- the comment at
    that loop says so, because `atexit` and the signal handler run on one
    thread and the temp files, database connections and file handles belong to
    several.

    The `_scopes` setter re-registers the stack it installs:

        if self._thread_local.stack not in self._live_stacks:
            self._live_stacks.append(self._thread_local.stack)

    Inverted, the condition is only true for a stack already present, and the
    setter always installs a freshly built list -- so nothing is ever
    registered. Every resource in a nested scope then survives global cleanup:
    no error, no warning, and a temp directory or an open connection left
    behind at exit.

    That is invisible to a test that registers a resource and cleans it up in
    the same breath, because the *current* thread's scope is reachable through
    `_current_scope` regardless. It is only visible through `cleanup_all`,
    which is the path that actually runs at exit.
    """

    @staticmethod
    def _registry_with_a_nested_resource():
        from heldtospec.resources import CleanupEntry, CleanupPriority, CleanupRegistry

        registry = CleanupRegistry()
        released: list[str] = []
        entry = CleanupEntry(
            name="open_handle",
            callback=lambda: released.append("open_handle"),
            priority=CleanupPriority.HIGH,
        )
        registry._scopes = [{}, {"open_handle": entry}]
        return registry, released

    def test_a_nested_scopes_resource_is_released_at_global_cleanup(self):
        registry, released = self._registry_with_a_nested_resource()

        registry.cleanup_all()

        assert released == ["open_handle"], (
            "a resource in a nested scope was not reached by global cleanup, "
            "which is where a temp file or a connection is left behind"
        )

    def test_the_stack_is_registered_when_it_is_installed(self):
        registry, _released = self._registry_with_a_nested_resource()

        assert registry._live_stacks, (
            "an unregistered stack is invisible to cleanup_all, and every "
            "resource in it leaks"
        )

    def test_a_root_scope_resource_is_released_too(self):
        """Non-vacuity: cleanup must not be reaching everything by another
        route, or the row above passes without the registration."""
        from heldtospec.resources import CleanupEntry, CleanupPriority, CleanupRegistry

        registry = CleanupRegistry()
        released: list[str] = []
        registry._scopes = [
            {
                "root_handle": CleanupEntry(
                    name="root_handle",
                    callback=lambda: released.append("root_handle"),
                    priority=CleanupPriority.HIGH,
                )
            }
        ]

        registry.cleanup_all()

        assert released == ["root_handle"]

    def test_resetting_the_scopes_clears_what_was_there(self):
        """The other thing the registration buys: a later reset can find and
        empty the stack it replaced."""
        registry, released = self._registry_with_a_nested_resource()

        registry._scopes = [{}]
        registry.cleanup_all()

        assert released == [], "a replaced scope was cleaned up anyway"


class TestWhenARouteIsUnavailable:
    """Each route answers None when it cannot read, and the caller moves on."""

    def test_without_psutil_that_route_declines(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "psutil", None)

        assert resources._rss_from_psutil() is None

    def test_a_psutil_that_cannot_read_the_process_declines(self, monkeypatch):
        """psutil.Error, or a sandbox that hides the process."""

        def _denied():
            raise PermissionError("process hidden")

        fake = SimpleNamespace(Process=_denied)
        monkeypatch.setitem(sys.modules, "psutil", fake)

        assert resources._rss_from_psutil() is None

    def test_without_resource_that_route_declines(self, monkeypatch):
        """Windows has no `resource` module."""
        monkeypatch.setitem(sys.modules, "resource", None)

        assert resources._peak_rss_from_getrusage() is None

    def test_with_no_route_at_all_the_reading_is_zero(self, monkeypatch):
        """Zero, which callers treat as "unknown", rather than a crash."""
        for route in ("_rss_from_proc", "_rss_from_psutil", "_peak_rss_from_getrusage"):
            monkeypatch.setattr(resources, route, lambda: None)

        assert resources.get_current_memory_usage() == 0

    def test_the_first_route_that_answers_wins(self, monkeypatch):
        monkeypatch.setattr(resources, "_rss_from_proc", lambda: None)
        monkeypatch.setattr(resources, "_rss_from_psutil", lambda: 7)
        monkeypatch.setattr(resources, "_peak_rss_from_getrusage", lambda: 9)

        assert resources.get_current_memory_usage() == 7
