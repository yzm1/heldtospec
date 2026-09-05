"""Two memory readings, two units, and names that do not say which.

    heldtospec.resources.get_current_memory_usage()  -> bytes
    heldtospec.memory.utils.get_memory_usage()       -> megabytes

Nothing in either name distinguishes them and they differ by a factor of
1,048,576. `pipeline_executor.py` uses the first and divides by 1024*1024 to
fill `TaskResult.memory_delta_mb`; reaching for the second there, or dropping
the division, produces a plausible small number either way -- a task reported
as using 0.00003 MB, or 61,000,000 MB, neither of which any test looking at
relative sizes would notice.

Mutation left both `/` and `*` alive on that conversion in
`pipeline_executor.py`, which is what prompted checking the unit rather than
assuming it. The division turned out to be correct. This file is what makes
that stay true: it asserts each function's unit directly, and asserts the
relationship between them, so a change to either side has to be deliberate.

The scale bounds are deliberately wide. This is a unit check, not a memory
budget: any machine running the suite is somewhere inside them, and the wrong
unit is six orders of magnitude outside.
"""

from __future__ import annotations

import pytest

from heldtospec.memory.utils import get_memory_usage
from heldtospec.resources import get_current_memory_usage

#: A Python process running Polars is over 8 MiB and under a terabyte. Both
#: ends are far from any real reading and far from the wrong unit.
FLOOR_MB = 8
CEILING_MB = 1024 * 1024


def test_the_resources_reading_is_bytes():
    """It feeds `memory_delta_mb` through an explicit division, so bytes is
    the premise that division depends on."""
    value = get_current_memory_usage()

    assert isinstance(value, int), type(value)
    assert FLOOR_MB * 1024 * 1024 < value < CEILING_MB * 1024 * 1024, value


def test_the_memory_utils_reading_is_megabytes():
    """Its docstring says MB and its callers format it as MB."""
    value = get_memory_usage()

    assert FLOOR_MB < value < CEILING_MB, value


def test_the_two_agree_once_the_unit_is_accounted_for():
    """The relationship, stated so that changing one side breaks here.

    Read moments apart from the same process, so they are close but not
    equal -- allocation continues between the two calls. A generous tolerance
    still separates "same number, different unit" from "different unit
    entirely": being wrong by 1024*1024 is off by six orders of magnitude, and
    being wrong by 1024 by three.
    """
    in_bytes = get_current_memory_usage()
    in_megabytes = get_memory_usage()

    converted = in_bytes / (1024 * 1024)
    assert converted == pytest.approx(in_megabytes, rel=0.25), (
        f"{in_bytes} bytes is {converted:.1f} MB, but the megabyte reading "
        f"says {in_megabytes:.1f}"
    )
