"""A hook entry point that is not a hook, refused for the right reason.

`_plan_hooks` loads every `heldtospec.hooks` entry point and requires the
object behind it to be a `PipelineHook` subclass:

    if not isinstance(implementation, type) or not issubclass(implementation, PipelineHook):
        raise PluginLoadError(...)

The `or` is doing real work and the order matters. `issubclass` raises
`TypeError` when its first argument is not a class, so the isinstance check is
what makes the second safe to evaluate. `and` requires both to hold, which
evaluates `issubclass` on a non-class and raises `TypeError: issubclass() arg
1 must be a class` -- a message about Python's argument types, out of a
function the user has never heard of, for a mistake that is theirs to fix and
easy to describe.

The mistake is an ordinary one: an entry point pointing at an instance, a
factory function, or a module instead of the class. It deserves the error that
names the plugin and says what was expected.
"""

from __future__ import annotations

from importlib.metadata import EntryPoint

import pytest

from heldtospec.errors import PluginLoadError
from heldtospec.hooks import PipelineHook
from heldtospec.planning import _plan_hooks
from heldtospec.plugin_contract import DiscoveredPlugin


def entry_point_yielding(implementation) -> DiscoveredPlugin:
    """A discovered hook plugin whose `load()` returns whatever is given."""
    raw = EntryPoint(name="probe_hook", value="probe:Hook", group="heldtospec.hooks")

    class Fake(DiscoveredPlugin):
        def load(self):
            return implementation

    return Fake(
        group="heldtospec.hooks",
        name=raw.name,
        value=raw.value,
        distribution="probe-hooks",
        distribution_version="1.0",
        heldtospec_requirement=None,
        entry_point=raw,
    )


@pytest.fixture
def hooks_from(monkeypatch):
    def install(implementation):
        monkeypatch.setattr(
            "heldtospec.planning.discover_entry_points",
            lambda group, **kwargs: (
                (entry_point_yielding(implementation),)
                if group == "heldtospec.hooks"
                else ()
            ),
        )

    return install


class RealHook(PipelineHook):
    pass


def a_function() -> None:  # pragma: no cover - never called
    """The shape an entry point pointing at a factory produces."""


class TestWhatMayBeAHook:
    def test_a_pipeline_hook_subclass_is_planned(self):
        """The control: without it, "refused" could be true of everything."""
        planned = _plan_hooks_with(RealHook)

        assert len(planned) == 1
        assert planned[0].name == "probe_hook"

    @pytest.mark.parametrize(
        "implementation",
        [a_function, RealHook(), "heldtospec.hooks", 42],
        ids=["function", "instance", "string", "number"],
    )
    def test_something_that_is_not_a_class_is_refused_by_name(
        self, implementation, hooks_from
    ):
        """`issubclass` raises TypeError on each of these; the isinstance
        check is what stops it being reached."""
        hooks_from(implementation)

        with pytest.raises(PluginLoadError) as excinfo:
            _plan_hooks()

        message = str(excinfo.value)
        assert "probe_hook" in message, message
        assert "PipelineHook subclass" in message, message

    def test_a_class_that_is_not_a_hook_is_refused_too(self, hooks_from):
        """The second clause, on an input the first one passes."""

        class NotAHook:
            pass

        hooks_from(NotAHook)

        with pytest.raises(PluginLoadError, match="PipelineHook subclass"):
            _plan_hooks()


def _plan_hooks_with(implementation):
    from unittest.mock import patch

    with patch(
        "heldtospec.planning.discover_entry_points",
        lambda group, **kwargs: (
            (entry_point_yielding(implementation),)
            if group == "heldtospec.hooks"
            else ()
        ),
    ):
        return _plan_hooks()
