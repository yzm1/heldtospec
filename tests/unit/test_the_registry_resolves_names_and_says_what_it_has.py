"""Four decisions in the registry: which name, which category, and what it
says when a name is not there.

Continuing `registry.py` from 78.7%. Each of these executes on an ordinary
registration and none of them was distinguished by anything.

The one a user meets is the not-found message. `available or 'None
registered.'` becoming `and` inverts it: with 86 metrics loaded the message
reads **"Available metrics: None registered."**, and the reader goes off to
debug an installation that is fine, having actually made a typo. The same
expression appears twice, in `metric()` and in `get_metric_metadata()`, so
both are exercised.

Mutation score for `registry.py`: 59 of 61, with this file,
`test_a_metric_registered_twice_is_reported.py` and the five beside them. Both
survivors are the same line, and both are equivalent:

    if not metric_name and not is_class and hasattr(target, "name"):
        metric_name = target.name

For a function the decorated object *is* the target, so the line above already
read that same attribute; for a class the guard is skipped, and an instance
inherits the class attribute anyway. The only reachable case is a target whose
`name` is falsy, where the assignment copies a falsy value that the next line
overrides. Measured as well as argued: each mutant was run against the whole
package and the registered names came back identical.

The others decide identity. A function carrying a `name` attribute registers
under that name rather than `__name__`, which is how a factory-built metric
gets a stable name; an explicitly declared `category` must survive the
inference that fills one in for third-party metrics; and `capabilities` given
as any iterable has to reach the registry as a set, because that is what every
comparison downstream assumes.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.capabilities import ScopeCapability
from heldtospec.errors import ConfigError
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.metric_result import MetricResult
from heldtospec.registry import (
    _REGISTRY,
    MetricCategory,
    get_metric_metadata,
    metric,
    register,
)

# The not-found message quotes the registry, so a module that never loads it
# tests the empty case by accident. `test_it_lists_what_is_registered` asserts
# the registry is populated before reading the message, and caught exactly
# that on the first run.
discover_and_load_all_metrics()


def probe(df: pl.LazyFrame) -> MetricResult:
    return MetricResult(value=1.0)


class TestWhatItSaysAboutANameItDoesNotHave:
    """A typo is the common case, so the message has to serve it."""

    @pytest.mark.parametrize("lookup", [metric, get_metric_metadata])
    def test_it_lists_what_is_registered(self, lookup):
        assert _REGISTRY, "the registry is empty; this test proves nothing"

        with pytest.raises(ConfigError) as excinfo:
            lookup("rwo_count")

        message = str(excinfo.value)
        assert "None registered" not in message, (
            "the registry holds metrics and the message says none are "
            f"registered, which sends the reader to debug their install:\n{message}"
        )
        assert "row_count" in message, message

    @pytest.mark.parametrize("lookup", [metric, get_metric_metadata])
    def test_it_names_the_metric_that_was_asked_for(self, lookup):
        with pytest.raises(ConfigError, match="rwo_count"):
            lookup("rwo_count")


class TestWhichNameAMetricRegistersUnder:
    def test_a_name_attribute_on_a_function_wins_over_its_own_name(
        self, registry_cleanup
    ):
        """How a factory-built metric gets a stable name: the function is
        generated, so `__name__` is whatever the factory called it."""

        def generated(df: pl.LazyFrame) -> MetricResult:
            return MetricResult(value=1.0)

        generated.name = "chosen_name"
        register(description="d")(generated)

        assert "chosen_name" in _REGISTRY
        assert "generated" not in _REGISTRY

    def test_without_one_the_function_name_is_used(self, registry_cleanup):
        """The control, so "the attribute wins" is about the attribute."""
        register(description="d")(probe)

        assert "probe" in _REGISTRY


class TestTheDeclaredCategoryIsKept:
    def test_an_explicit_category_survives_inference(self, registry_cleanup):
        """Inference exists to fill in `other` for third-party metrics. It
        must not overwrite a category the author actually declared."""

        def declared(df: pl.LazyFrame) -> MetricResult:
            return MetricResult(value=1.0)

        register(description="d", category=MetricCategory.UNIQUENESS)(declared)

        assert _REGISTRY["declared"].category == MetricCategory.UNIQUENESS

    def test_a_core_metric_gets_its_category_from_its_module(self):
        """The inference itself, on a metric that ships with the package.

        `column_mean` declares no category and lives under
        `heldtospec.metrics.basic_stats`, so the module table supplies one --
        without it, `plugins list` shows eighty rows of `other`.
        """
        assert get_metric_metadata("column_mean").category != MetricCategory.OTHER


class TestCapabilitiesReachTheRegistryAsASet:
    def test_a_list_is_coerced(self, registry_cleanup):
        """Every comparison downstream does set arithmetic on this."""

        def listed(df: pl.LazyFrame) -> MetricResult:
            return MetricResult(value=1.0)

        register(description="d", capabilities=[ScopeCapability(1)])(listed)

        stored = _REGISTRY["listed"].capabilities
        assert isinstance(stored, set), type(stored)
        assert stored == {ScopeCapability(1)}

    def test_a_set_is_left_alone(self, registry_cleanup):
        def already(df: pl.LazyFrame) -> MetricResult:
            return MetricResult(value=1.0)

        register(description="d", capabilities={ScopeCapability(1)})(already)

        assert _REGISTRY["already"].capabilities == {ScopeCapability(1)}


class TestRestoringAModulesOwnRegistrations:
    """`_restore_module_registrations` puts a reloaded module's metrics back.

    Reloading a module changes the identity of everything it defines, so the
    registry is repaired from the metadata each `@register` left on its
    target. The scan keeps what the module *defines* and skips what it merely
    re-exports, because a re-export's `__module__` points at the defining
    module, which will restore it when discovery reaches it.

    Inverting that comparison restores only the re-exports -- so a reloaded
    module loses its own metrics, and gains duplicates of other modules'.
    """

    def _module_with(self, *members):
        import types

        module = types.ModuleType("fake_metrics_module")
        for member in members:
            setattr(module, member.__name__, member)
        return module

    def _registered(self, name: str, module_name: str):
        def defined(df: pl.LazyFrame) -> MetricResult:
            return MetricResult(value=1.0)

        defined.__name__ = name
        defined.__module__ = module_name
        register(description="d")(defined)
        return defined

    def test_a_metric_the_module_defines_is_restored(self, registry_cleanup):
        from heldtospec.registry import _restore_module_registrations

        mine = self._registered("defined_here", "fake_metrics_module")
        module = self._module_with(mine)
        del _REGISTRY["defined_here"]

        restored = _restore_module_registrations(module)

        assert restored == 1
        assert "defined_here" in _REGISTRY

    def test_a_re_export_is_left_to_its_own_module(self, registry_cleanup):
        """The other half, and the reason the comparison exists."""
        from heldtospec.registry import _restore_module_registrations

        borrowed = self._registered("defined_elsewhere", "some.other.module")
        module = self._module_with(borrowed)
        del _REGISTRY["defined_elsewhere"]

        restored = _restore_module_registrations(module)

        assert restored == 0
        assert "defined_elsewhere" not in _REGISTRY

    def test_a_module_holding_both_restores_only_its_own(self, registry_cleanup):
        """The case a single comparison decides, with both kinds present."""
        from heldtospec.registry import _restore_module_registrations

        mine = self._registered("defined_here", "fake_metrics_module")
        borrowed = self._registered("defined_elsewhere", "some.other.module")
        module = self._module_with(mine, borrowed)
        del _REGISTRY["defined_here"]
        del _REGISTRY["defined_elsewhere"]

        restored = _restore_module_registrations(module)

        assert restored == 1
        assert "defined_here" in _REGISTRY
        assert "defined_elsewhere" not in _REGISTRY
