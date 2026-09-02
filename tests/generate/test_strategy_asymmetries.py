"""Three ways a strategy quietly gave a column something other than it asked for.

The four strategies are meant to be four implementations of one contract, so
they are best read side by side: what one of them does about a declared option,
all four should do about it or say why not.
"""

import logging

import numpy as np
import pytest

from heldtospec.generate.models import ColumnSpec, DataType, DistributionType
from heldtospec.generate.strategies.numeric import NumericGenerator
from heldtospec.generate.strategies.string import StringGenerator
from heldtospec.generate.strategies.temporal import TemporalGenerator


def _ints(distribution: DistributionType, *, unique: bool, count: int = 400):
    spec = ColumnSpec(
        name="c",
        data_type=DataType.INTEGER,
        distribution=distribution,
        min_value=0,
        max_value=1000,
        unique=unique,
    )
    return NumericGenerator(spec, seed=1).generate(count)


def test_unique_exponential_integers_are_not_secretly_uniform():
    """`unique: true` must not replace the distribution the column asked for.

    The uniqueness fast path skipped only NORMAL, so an EXPONENTIAL integer
    column fell into a plain uniform sample - element for element the same
    array a UNIFORM column produced from the same seed.
    """
    assert _ints(DistributionType.EXPONENTIAL, unique=True, count=50) != _ints(
        DistributionType.UNIFORM, unique=True, count=50
    )


def test_unique_exponential_keeps_its_skew():
    """Not merely different from uniform - still exponentially skewed."""
    skewed = _ints(DistributionType.EXPONENTIAL, unique=True)
    flat = _ints(DistributionType.UNIFORM, unique=True)

    # An exponential draw over [0, 1000] piles up near the low end, so its
    # median sits well below the midpoint a uniform draw centres on.
    assert np.median(skewed) < np.median(flat) - 50
    # ...while still honouring the constraints that made it take this path.
    assert len(set(skewed)) == len(skewed)
    assert min(skewed) >= 0
    assert max(skewed) <= 1000


def test_unique_uniform_integers_still_take_the_cheap_path():
    """The guard is an allow-list, so it must not have cost UNIFORM its path.

    Sampling a `range` rather than materialising it is what keeps a wide id
    range from allocating gigabytes; drawing 5 values from 50 million must
    still be instant.
    """
    spec = ColumnSpec(
        name="id",
        data_type=DataType.INTEGER,
        min_value=1,
        max_value=50_000_000,
        unique=True,
    )
    values = NumericGenerator(spec, seed=1).generate(5)
    assert len(set(values)) == 5


def test_string_column_announces_a_distribution_it_cannot_honour(caplog):
    """Boolean and temporal both warn here; string was the silent one."""
    spec = ColumnSpec(
        name="notes",
        data_type=DataType.STRING,
        distribution=DistributionType.NORMAL,
    )
    with caplog.at_level(logging.WARNING, logger="heldtospec"):
        StringGenerator(spec, seed=1).generate(3)

    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("notes" in m and "normal" in m for m in warnings), warnings


def test_string_categorical_stays_quiet():
    """The warning must fire on the unsupported case only, not on every string.

    A vacuous version of the test above would pass on a strategy that warned
    unconditionally.
    """
    spec = ColumnSpec(
        name="status",
        data_type=DataType.STRING,
        distribution=DistributionType.CATEGORICAL,
        allowed_values=["red", "green"],
    )
    records: list[logging.LogRecord] = []
    handler = logging.Handler()
    handler.emit = records.append  # type: ignore[method-assign]
    logger = logging.getLogger("heldtospec")
    logger.addHandler(handler)
    try:
        values = StringGenerator(spec, seed=1).generate(5)
    finally:
        logger.removeHandler(handler)

    assert set(values) <= {"red", "green"}
    assert [r for r in records if r.levelno >= logging.WARNING] == []


@pytest.mark.parametrize("data_type", [DataType.DATETIME, DataType.DATE])
def test_unbounded_temporal_column_is_reproducible(data_type):
    """The wall clock is not an input to a seeded run.

    With no declared bounds the default window ran to `datetime.now()`, so two
    seeded runs milliseconds apart disagreed - against the documented promise
    that a fixed seed reproduces the values.
    """
    spec = ColumnSpec(name="ts", data_type=data_type)

    first = TemporalGenerator(spec, seed=42).generate(20)
    second = TemporalGenerator(spec, seed=42).generate(20)

    assert first == second


def test_declared_temporal_bounds_still_win():
    """Fixing the default must not have overridden an explicit window."""
    spec = ColumnSpec(
        name="ts",
        data_type=DataType.DATE,
        min_value="2023-01-01",
        max_value="2023-01-31",
    )
    values = TemporalGenerator(spec, seed=42).generate(50)
    assert all(v.year == 2023 and v.month == 1 for v in values)
