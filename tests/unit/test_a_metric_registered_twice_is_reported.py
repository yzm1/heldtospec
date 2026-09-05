"""Re-registering a metric name: reload, or a plugin taking over a built-in?

The registry answers to a name, and a plugin can register any name it likes --
including one a built-in already holds. `docs/TESTING_STRATEGY.md` names the
risk for this surface as "a plugin silently shadowing a built-in; duplicate
names resolved by import order", and the code guards it by comparing the two
registrations field by field:

    if (existing.description == description
        and existing.category == category
        and existing.capabilities == capabilities
        and existing.input_mode == input_mode
        and existing.returns == returns
        and existing.parameters == parameters):
        ...debug: likely a module reload
    else:
        ...warning: DIFFERENT metadata, overwriting previous definition

Six comparisons, and mutation left every one alive: nothing distinguished the
two outcomes. Flip any single `==` and a registration differing *only* in that
field is filed as a harmless reload, so the warning that a plugin has taken
over a built-in never prints -- and the user's data is validated by code they
did not choose, with the tool reporting nothing unusual.

One case per field, because that is the only way a single flipped comparison
is visible: a registration that differs in two fields is still caught by the
other five.
"""

from __future__ import annotations

import logging

import polars as pl
import pytest

from heldtospec.capabilities import MetricInputMode, ScopeCapability
from heldtospec.metric_result import MetricResult
from heldtospec.registry import MetricCategory, register

NAME = "shadow_probe"

BASE: dict = {
    "description": "the original",
    "category": MetricCategory.COMPLETENESS,
    "capabilities": set(),
    "input_mode": MetricInputMode.COLUMN,
    "returns": "MetricResult",
    "parameters": None,
}

#: One differing value per field. Each is a plausible thing a plugin author
#: would write, not a sentinel -- the point is that an ordinary disagreement
#: is reported.
DIFFERENT = {
    "description": "a plugin's own idea of this metric",
    "category": MetricCategory.UNIQUENESS,
    "capabilities": {ScopeCapability(1)},
    "input_mode": MetricInputMode.SLICE,
    "returns": "float",
    "parameters": {
        "p": {"type": int, "required": False, "default": 1, "description": "p"}
    },
}


def register_probe(**metadata) -> None:
    """Register a metric called `shadow_probe` with the given metadata."""

    class Probe:
        name = NAME

        def __call__(self, df: pl.LazyFrame) -> MetricResult:
            return MetricResult(value=1.0)

    register(**metadata)(Probe)


@pytest.fixture
def registered(registry_cleanup, caplog):
    """A first registration, with the log cleared so only the second is read."""
    register_probe(**BASE)
    caplog.clear()
    return caplog


@pytest.mark.parametrize("field", sorted(DIFFERENT))
def test_a_difference_in_any_single_field_is_reported(field, registered):
    """A registration differing in exactly one field is not a reload."""
    metadata = {**BASE, field: DIFFERENT[field]}

    with registered.at_level(logging.DEBUG, logger="heldtospec"):
        register_probe(**metadata)

    assert "DIFFERENT metadata" in registered.text, (
        f"a re-registration differing only in {field!r} was filed as a module "
        f"reload; a plugin overriding a built-in this way says nothing:\n"
        f"{registered.text}"
    )


def test_an_identical_re_registration_is_treated_as_a_reload(registered):
    """The other half. Without it, "warns" could be true of every
    re-registration, and the warning would be noise a reader learns to
    ignore -- which is how a real shadowing gets missed."""
    with registered.at_level(logging.DEBUG, logger="heldtospec"):
        register_probe(**BASE)

    assert "DIFFERENT metadata" not in registered.text, registered.text
    assert "Re-registering identical metric" in registered.text, registered.text


def test_the_differing_values_really_differ():
    """Guards the table itself: a `DIFFERENT` entry equal to its `BASE`
    counterpart would make that field's case pass vacuously."""
    for field, value in DIFFERENT.items():
        assert value != BASE[field], field


def test_the_table_covers_every_field_the_guard_compares():
    """Derived from the guard rather than trusted: a field added to the
    comparison and not to this table would go unswept."""
    import inspect

    from heldtospec import registry

    source = inspect.getsource(registry)
    start = source.index("existing_metadata.description == metric_description")
    clause = source[start : source.index("):", start)]

    compared = {
        line.split("existing_metadata.")[1].split()[0]
        for line in clause.splitlines()
        if "existing_metadata." in line
    }
    assert compared == set(DIFFERENT), (compared, set(DIFFERENT))
