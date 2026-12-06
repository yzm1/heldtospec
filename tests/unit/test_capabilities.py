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
    """The same mismatch must render identically in every process.

    Sets iterate in a per-process order, so a message built straight from a
    set changed from run to run. Every list in the message is sorted.
    """
    from heldtospec import registry  # noqa: PLC0415
    from heldtospec.config import AnalysisTask  # noqa: PLC0415
    from heldtospec.errors import ConfigError  # noqa: PLC0415
    from heldtospec.metric_result import MetricResult  # noqa: PLC0415
    from heldtospec.validator import validate_metric_capabilities  # noqa: PLC0415

    required = {
        ScopeCapability.ITERATES_OVER_COLUMNS,
        ScopeCapability.ACCEPTS_DATASOURCE_GROUPING,
        ScopeCapability.PROVIDES_AGGREGATE_SLICE,
    }
    saved = registry._REGISTRY.copy()
    try:

        @registry.register(capabilities=required)
        def needs_three_capabilities(df):
            return MetricResult(value=1)

        task = AnalysisTask(
            name="t",
            dataset="d",
            default_metrics=["needs_three_capabilities"],
            view="columns",
        )
        with pytest.raises(ConfigError) as raised:
            validate_metric_capabilities(task, set())
    finally:
        registry._REGISTRY.clear()
        registry._REGISTRY.update(saved)

    names = sorted(c.name for c in required)
    assert f"needs capabilities {names}" in str(raised.value)
    assert f"(Missing: {names})" in str(raised.value)
