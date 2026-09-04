"""What `heldtospec.memory` answers when it cannot measure anything.

psutil is optional (`heldtospec[memory]`), and every function here is written
to keep working without it. That fallback was undocumented and untested in
both directions at once: no test named these functions, and two docstrings
claimed `Raises: ImportError` for bodies that catch ImportError and return a
value instead. A caller reading either docstring would have wrapped the call
in a try/except that can never fire, and never handled the 0.0 that actually
arrives.

The distinction that matters is between "measured zero" and "did not measure".
`get_memory_usage` returns 0.0 for the second, which is indistinguishable from
the first by value alone -- so the contract is that it warns, and that is
asserted here rather than left to the reader.
"""

from __future__ import annotations

import logging
import re
import sys
from unittest.mock import patch

import pytest

from heldtospec.memory.utils import (
    check_memory_available,
    format_bytes,
    get_memory_usage,
    get_system_memory_info,
)


@pytest.fixture
def without_psutil():
    """Make `import psutil` raise, the way a bare install behaves.

    Setting the entry to None is what CPython treats as a halted import, so
    the module's own `except ImportError` runs against a real ImportError
    rather than a stubbed sentinel that would take a different branch.
    """
    with patch.dict(sys.modules, {"psutil": None}):
        yield


class TestWithoutPsutil:
    def test_usage_reports_zero_and_says_why(self, without_psutil, caplog):
        """0.0 is not a measurement, so it must not arrive silently."""
        with caplog.at_level(logging.WARNING, logger="heldtospec.memory.utils"):
            assert get_memory_usage() == 0.0

        assert "psutil" in caplog.text
        assert "heldtospec[memory]" in caplog.text

    def test_a_memory_check_that_cannot_run_does_not_block_the_run(
        self, without_psutil, caplog
    ):
        """Unmeasurable must not mean unavailable.

        Returning False here would refuse to proceed on the strength of a
        measurement that was never taken -- a missing optional dependency
        would stop a pipeline that had ample memory.
        """
        with caplog.at_level(logging.WARNING, logger="heldtospec.memory.utils"):
            assert check_memory_available(required_mb=10**9) is True

        assert "psutil" in caplog.text

    def test_system_info_is_absent_rather_than_invented(self, without_psutil):
        """None, not a dict of zeros: the caller can tell it got nothing."""
        assert get_system_memory_info() is None


class TestWithPsutil:
    """psutil is installed in the dev environment, so the real path is live."""

    def test_usage_is_a_positive_number_of_megabytes(self):
        usage = get_memory_usage()
        assert usage > 0.0, "the running process is using some memory"
        # Polars and Python alone exceed a megabyte and no test process is
        # near a terabyte; this is a unit check, not a size check.
        assert 1.0 < usage < 10**6

    def test_a_request_larger_than_the_machine_is_refused(self, caplog):
        """The guard's whole purpose: say no before the allocation fails."""
        with caplog.at_level(logging.WARNING, logger="heldtospec.memory.utils"):
            assert check_memory_available(required_mb=10**9) is False

        assert "Low memory" in caplog.text

    def test_the_refusal_states_both_figures_in_units_a_person_can_read(self, caplog):
        """The warning is the only thing a person sees, so its units must land.

        Both figures are megabytes converted to bytes for `format_bytes`. Drop
        the conversion and the message reports a machine with "7.6 KB
        available" -- a number that reads as a catastrophe and is really just
        the wrong unit. A request for exactly 1 TB is used because it renders
        as a round literal this test can name without restating the
        arithmetic.
        """
        one_tb_in_mb = 1024 * 1024

        with caplog.at_level(logging.WARNING, logger="heldtospec.memory.utils"):
            assert check_memory_available(one_tb_in_mb, buffer_mb=0) is False

        assert "1.0 TB needed" in caplog.text, caplog.text
        assert re.search(r"[\d.]+ [GM]B available", caplog.text), caplog.text

    def test_a_request_the_machine_can_meet_is_allowed(self):
        assert check_memory_available(required_mb=1, buffer_mb=0) is True

    def test_exactly_enough_memory_is_enough(self, monkeypatch):
        """ "Sufficient" includes the exact figure, and only a fixed reading
        can say so.

        The real number moves between the call that reads it and the call that
        tests it, so the boundary is unreachable against a live machine -- and
        it is the one value where `<` and `<=` disagree. A request that fits
        exactly must be allowed; refusing it would deny the last megabyte on
        a machine that has it.
        """
        import psutil

        class Reading:
            total = 8 * 1024**3
            available = 2 * 1024**3  # exactly 2048 MB
            used = 6 * 1024**3
            percent = 75.0

        monkeypatch.setattr(psutil, "virtual_memory", lambda: Reading())

        assert check_memory_available(2048.0, buffer_mb=0) is True
        assert check_memory_available(2048.5, buffer_mb=0) is False
        assert check_memory_available(1048.0, buffer_mb=1000) is True
        assert check_memory_available(1048.0, buffer_mb=1001) is False

    def test_the_buffer_is_counted_against_what_is_available(self):
        """`buffer_mb` is headroom, not decoration.

        A request that fits only because the buffer was ignored must be
        refused, which is the difference between the two calls below.
        """
        info = get_system_memory_info()
        assert info is not None
        available = info["available_mb"]

        assert check_memory_available(available - 100, buffer_mb=0) is True
        assert check_memory_available(available - 100, buffer_mb=1000) is False

    def test_system_info_reports_the_four_documented_keys(self):
        info = get_system_memory_info()
        assert info is not None
        assert set(info) == {"total_mb", "available_mb", "used_mb", "percent"}
        assert info["total_mb"] >= info["available_mb"] > 0
        assert 0 <= info["percent"] <= 100

    def test_the_figures_are_megabytes_and_not_some_other_unit(self):
        """Every key ends in `_mb`, so the conversion is the contract.

        Relative checks -- total >= available, percent in range -- hold just
        as well if all four are bytes, so they cannot see a wrong divisor.
        `total` is the one figure that does not move between two calls, so it
        is compared against psutil directly; the others are pinned by scale,
        which is enough to separate megabytes from bytes by six orders of
        magnitude.
        """
        import psutil

        info = get_system_memory_info()
        assert info is not None

        vm = psutil.virtual_memory()
        assert info["total_mb"] == pytest.approx(vm.total / (1024 * 1024))

        # No machine running this has under 128 MB or over 100 TB of RAM, and
        # the same figure in bytes or gigabytes falls outside that window.
        assert 128 < info["total_mb"] < 10**8
        assert 0 < info["used_mb"] < info["total_mb"]


class TestFormatBytes:
    """The unit rolls over at 1024, and the boundary is where it must be.

    The docstring examples cover 1024 and 1.5 GB. Neither sits on the
    comparison, and nothing covered a negative size at all -- which the `abs`
    in the implementation shows was meant to work.
    """

    @pytest.mark.parametrize(
        ("size", "expected"),
        [
            (0, "0.0 B"),
            (1023, "1023.0 B"),
            (1024, "1.0 KB"),
            (1024**2, "1.0 MB"),
            (1024**3, "1.0 GB"),
            (1024**4, "1.0 TB"),
            (1024**5, "1.0 PB"),
            (1024**6, "1024.0 PB"),
        ],
    )
    def test_each_unit_starts_at_its_own_boundary(self, size, expected):
        assert format_bytes(size) == expected

    def test_a_negative_size_keeps_its_sign_and_its_unit(self):
        """`abs` in the comparison is only meaningful if this works."""
        assert format_bytes(-1024) == "-1.0 KB"
        assert format_bytes(-512) == "-512.0 B"
