"""The guard between planning and running, and where a version comes from.

Two decisions left in `planning.py` after the plan's own contents were held.

`_require_same_implementation` compares what was planned against what resolves
at run time:

    if planned != current or planned.implementation_ref is not current.implementation_ref:
        raise ConfigError("Execution plan implementation changed after planning")

`implementation_ref` is declared `compare=False`, so two identities naming the
same plugin at the same version are *equal* while pointing at different
objects -- which is exactly what a reload, a monkeypatch, or a second
distribution shadowing the first produces. The `or` is the only thing that
looks at the object. `and` requires both to differ, so the identity check
alone decides, and a swapped implementation with an unchanged name and version
runs in place of the one that was planned. Nothing else would notice: the plan
still validates, the metric names still resolve, and the numbers come from
somewhere else.

`_module_version` decides whether a module's version is HeldToSpec's own or a
looked-up distribution's. That version goes into `PluginIdentity`, which goes
into `plan_id`, which is how two runs are told apart -- so getting it from the
wrong place changes what a stored baseline compares against.
"""

from __future__ import annotations

import pytest

from heldtospec import __version__
from heldtospec.errors import ConfigError
from heldtospec.planning import (
    PluginIdentity,
    _module_version,
    _require_same_implementation,
)


def identity(implementation_ref, *, version: str = "1.0") -> PluginIdentity:
    return PluginIdentity(
        group="heldtospec.metrics",
        name="probe",
        implementation="pkg.mod:Probe",
        version=version,
        implementation_ref=implementation_ref,
    )


class TestASwappedImplementation:
    def test_two_identities_naming_the_same_plugin_compare_equal(self):
        """The premise, and the reason the object check exists at all:
        `implementation_ref` is `compare=False`."""
        first, second = object(), object()

        assert identity(first) == identity(second)

    def test_a_different_object_behind_the_same_name_is_refused(self):
        """A reload, a monkeypatch, or a second distribution shadowing the
        first: same name, same version, different code."""
        planned = identity(object())
        current = identity(object())

        with pytest.raises(ConfigError, match="implementation changed after planning"):
            _require_same_implementation(planned, current)

    def test_the_same_object_is_accepted(self):
        """The control. Without it, "refused" would be true of every pair and
        the guard would stop every run."""
        shared = object()

        _require_same_implementation(identity(shared), identity(shared))

    def test_a_changed_version_is_refused_too(self):
        """The other half of the `or`: the identity comparison still counts."""
        shared = object()

        with pytest.raises(ConfigError, match="implementation changed after planning"):
            _require_same_implementation(
                identity(shared, version="1.0"), identity(shared, version="2.0")
            )

    def test_the_message_names_both_sides(self):
        """It is a mismatch, so the reader needs to see what changed."""
        with pytest.raises(ConfigError) as excinfo:
            _require_same_implementation(
                identity(object(), version="1.0"),
                identity(object(), version="2.0"),
            )

        message = str(excinfo.value)
        assert "1.0" in message and "2.0" in message, message
        assert "probe" in message, message


class TestWhereAModuleVersionComesFrom:
    @pytest.mark.parametrize(
        "module", ["heldtospec", "heldtospec.metrics", "heldtospec.metrics.basic_stats"]
    )
    def test_a_core_module_reports_heldtospecs_own_version(self, module):
        """`==` or `startswith`: the package itself and anything under it."""
        assert _module_version(module) == __version__

    def test_a_module_that_merely_starts_with_the_letters_does_not(self):
        """`heldtospec_llm` is a different distribution, not a submodule --
        which is why the check is `startswith("heldtospec.")` and not
        `startswith("heldtospec")`."""
        assert _module_version("heldtospec_llm.reasoning_checks") != __version__

    def test_an_unknown_module_still_returns_something(self):
        """The version reaches `plan_id`, so it has to be a string whatever
        happens -- an exception here would fail planning over a lookup."""
        assert isinstance(_module_version("no_such_package_anywhere"), str)
