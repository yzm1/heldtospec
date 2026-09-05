"""An output entry point that is not an output, refused for the right reason.

`OutputRegistry.load_plugins` requires the object behind a
`heldtospec.outputs` entry point to be a class carrying a callable `write`:

    if not isinstance(plugin_cls, type) or not callable(
        getattr(plugin_cls, "write", None)
    ):
        raise PluginLoadError(...)

Every clause of that guard survived mutation, and this repository already
holds the same test for two of its sibling groups --
`test_a_hook_plugin_must_be_a_hook` for `heldtospec.hooks` and
`test_a_plugin_that_registers_nothing_is_refused` for metric packages. The
outputs group was the one without it. That is the pattern this codebase has
paid for repeatedly: a contract enforced in several places, tested in some.

The `or` does real work here in the same way it does for hooks. `getattr` on a
non-class is safe, so the ordering is not load-bearing for exceptions, but the
*conjunction* is: requiring both failures means an entry point pointing at a
plain function -- which is a class-less object *and* has no `write` -- is the
only shape still refused, while a class without `write` and an instance that
happens to have one both sail through to be registered as outputs. The first
is then a `TypeError` at write time, in the middle of the run whose results it
was meant to record.

`override` is here for the same reason and is the sharper failure: it is
computed as `duplicate_policy == DuplicatePolicy.REPLACE`, and inverting that
comparison turns "replace on request" into "replace unless requested" --
silently shadowing a built-in output with a third-party one under the policy
that exists to forbid exactly that.
"""

from __future__ import annotations

from importlib.metadata import EntryPoint

import pytest

from heldtospec.errors import PluginLoadError, PluginRegistrationError
from heldtospec.output.base import OutputTarget
from heldtospec.output.registry import OutputRegistry
from heldtospec.plugin_contract import DiscoveredPlugin, DuplicatePolicy


def _entry_point_yielding(implementation) -> DiscoveredPlugin:
    raw = EntryPoint(name="probe_output", value="probe:Out", group="heldtospec.outputs")

    class Fake(DiscoveredPlugin):
        def load(self):
            return implementation

    return Fake(
        group="heldtospec.outputs",
        name=raw.name,
        value=raw.value,
        distribution="probe-outputs",
        distribution_version="1.0",
        heldtospec_requirement=None,
        entry_point=raw,
    )


@pytest.fixture
def outputs_from(monkeypatch):
    """Install one discovered output plugin and forget it afterwards."""
    saved = dict(OutputRegistry._registry)
    saved_loaded = OutputRegistry._plugins_loaded

    def install(implementation):
        OutputRegistry._plugins_loaded = False
        monkeypatch.setattr(
            "heldtospec.output.registry.discover_entry_points",
            lambda group, **kwargs: (_entry_point_yielding(implementation),),
        )

    yield install

    OutputRegistry._registry.clear()
    OutputRegistry._registry.update(saved)
    OutputRegistry._plugins_loaded = saved_loaded


class RealOutput(OutputTarget):
    def write(self, result, config) -> None:  # pragma: no cover - never called
        """A real one, so the refusals below are about the shape."""


class ClassWithoutWrite:
    """A class, and nothing else -- the commonest near-miss."""


class HasWriteButIsNotAClass:
    def write(self, result, config) -> None:  # pragma: no cover
        """An *instance* of this is what an entry point pointing at a
        singleton or a pre-built adapter loads."""


def a_function(result, config) -> None:  # pragma: no cover - never called
    """What an entry point pointing at a factory loads."""


class TestWhatMayBeAnOutput:
    def test_a_class_with_a_write_method_is_registered(self, outputs_from):
        outputs_from(RealOutput)

        OutputRegistry.load_plugins()

        assert OutputRegistry._registry["probe_output"] is RealOutput

    def test_a_class_with_no_write_is_refused(self, outputs_from):
        """Registered, it would raise `AttributeError` in the middle of the
        run whose results it was meant to record."""
        outputs_from(ClassWithoutWrite)

        with pytest.raises(PluginLoadError, match="callable write"):
            OutputRegistry.load_plugins()

    def test_an_instance_is_refused_even_though_it_has_write(self, outputs_from):
        """The clause the conjunction would lose. An instance passes the
        `write` check and fails the class check, and the registry stores
        classes -- it instantiates what it is given."""
        outputs_from(HasWriteButIsNotAClass())

        with pytest.raises(PluginLoadError, match="must be a class"):
            OutputRegistry.load_plugins()

    def test_a_function_is_refused(self, outputs_from):
        outputs_from(a_function)

        with pytest.raises(PluginLoadError, match="must be a class"):
            OutputRegistry.load_plugins()

    def test_a_module_is_refused(self, outputs_from):
        import json as some_module

        outputs_from(some_module)

        with pytest.raises(PluginLoadError, match="must be a class"):
            OutputRegistry.load_plugins()

    @pytest.mark.parametrize(
        "implementation", [ClassWithoutWrite, a_function], ids=["class", "function"]
    )
    def test_the_refusal_names_the_plugin_and_its_entry_point(
        self, implementation, outputs_from
    ):
        """A user cannot fix a plugin they cannot identify."""
        outputs_from(implementation)

        with pytest.raises(PluginLoadError) as raised:
            OutputRegistry.load_plugins()

        assert "probe_output" in str(raised.value)
        assert raised.value.details["entry_point"] == "heldtospec.outputs:probe:Out"


class TestReplacingAnExistingOutput:
    """`override` is computed from the policy, and the comparison decides
    whether a third-party plugin may shadow a built-in."""

    def test_a_duplicate_is_refused_under_the_default_policy(self, outputs_from):
        outputs_from(RealOutput)
        OutputRegistry._registry["probe_output"] = ClassWithoutWrite

        with pytest.raises(PluginRegistrationError, match="already registered"):
            OutputRegistry.load_plugins()

    def test_and_permitted_when_the_policy_asks_for_it(self, outputs_from):
        outputs_from(RealOutput)
        OutputRegistry._registry["probe_output"] = ClassWithoutWrite

        OutputRegistry.load_plugins(duplicate_policy=DuplicatePolicy.REPLACE)

        assert OutputRegistry._registry["probe_output"] is RealOutput

    def test_the_two_policies_do_not_agree(self, outputs_from):
        """Stated on its own because the inversion is silent in one
        direction: replacing when the policy forbids it shadows a built-in
        output with no error at all."""
        outputs_from(RealOutput)
        OutputRegistry._registry["probe_output"] = ClassWithoutWrite

        with pytest.raises(PluginRegistrationError):
            OutputRegistry.load_plugins(duplicate_policy=DuplicatePolicy.ERROR)


class TestRegisteringDirectly:
    """`register` is public, and its own guard is the same decision."""

    def test_registering_the_same_class_twice_is_not_a_duplicate(self):
        """Idempotence: re-importing a module must not be an error."""
        try:
            OutputRegistry.register("probe_direct", RealOutput)
            OutputRegistry.register("probe_direct", RealOutput)
        finally:
            OutputRegistry._registry.pop("probe_direct", None)

    def test_a_different_class_under_the_same_name_is(self):
        try:
            OutputRegistry.register("probe_direct", RealOutput)

            with pytest.raises(PluginRegistrationError, match="override=True"):
                OutputRegistry.register("probe_direct", ClassWithoutWrite)
        finally:
            OutputRegistry._registry.pop("probe_direct", None)

    def test_unless_override_is_passed(self):
        try:
            OutputRegistry.register("probe_direct", RealOutput)
            OutputRegistry.register("probe_direct", ClassWithoutWrite, override=True)

            assert OutputRegistry._registry["probe_direct"] is ClassWithoutWrite
        finally:
            OutputRegistry._registry.pop("probe_direct", None)
