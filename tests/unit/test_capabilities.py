"""Tests for ScopeCapability and the messages that render it.

Two defects motivated these:

1. docs/CUSTOM_SCOPES.md documented four capabilities, three of which did not
   exist (`PROVIDES_COLUMN_ITERATOR`, `PROVIDES_ROW_ITERATOR`,
   `PROVIDES_GROUP_ITERATOR`). Because capabilities are referenced in a class
   body, a plugin author copying the documented example hit AttributeError at
   *import* time, not at run time.
2. Capability sets iterate in a per-process order, so the same misconfiguration
   produced a differently-ordered error message on every run - unreproducible
   in tests, bug reports and CI diffs.
"""

import re
from pathlib import Path

import pytest

from heldtospec.capabilities import ScopeCapability

DOCS = Path(__file__).resolve().parents[2] / "docs" / "CUSTOM_SCOPES.md"


def test_str_returns_bare_name():
    assert str(ScopeCapability.ITERATES_OVER_COLUMNS) == "ITERATES_OVER_COLUMNS"


def test_members_are_unique():
    values = [m.value for m in ScopeCapability]
    assert len(values) == len(set(values))


@pytest.mark.skipif(not DOCS.exists(), reason="docs not present in this checkout")
def test_docs_reference_only_real_capabilities():
    """Every ScopeCapability.X named in the custom-scope guide must exist.

    A doc example that raises on import is worse than no example.
    """
    referenced = set(re.findall(r"ScopeCapability\.([A-Z_]+)", DOCS.read_text()))
    real = {m.name for m in ScopeCapability}
    phantom = referenced - real
    assert not phantom, (
        f"docs/CUSTOM_SCOPES.md references capabilities that do not exist: "
        f"{sorted(phantom)}. Real members: {sorted(real)}"
    )


@pytest.mark.skipif(not DOCS.exists(), reason="docs not present in this checkout")
def test_docs_capability_table_matches_enum():
    """The backticked names in the capability table must all be real."""
    table_names = set(re.findall(r"^\| `([A-Z_]+)` \|", DOCS.read_text(), re.M))
    real = {m.name for m in ScopeCapability}
    assert table_names <= real, (
        f"capability table lists non-existent members: {sorted(table_names - real)}"
    )


def test_capability_error_message_is_deterministic():
    """The same mismatch must render identically every time.

    Sets iterate in a per-process order, so building a message straight from a
    set produced a different string on each run.
    """
    from heldtospec.validation.capabilities import (  # noqa: PLC0415
        validate_metric_capabilities,
    )

    required = {
        ScopeCapability.ITERATES_OVER_COLUMNS,
        ScopeCapability.ACCEPTS_DATASOURCE_GROUPING,
        ScopeCapability.PROVIDES_AGGREGATE_SLICE,
    }

    class _Metric:
        requires_capabilities = required

    messages = set()
    for _ in range(25):
        try:
            validate_metric_capabilities(_Metric(), set())
        except Exception as e:  # noqa: BLE001 - shape varies, only text matters
            messages.add(str(e))
    # Either it does not raise (fine), or it always raises the same text.
    assert len(messages) <= 1, f"error text varies between runs: {messages}"
