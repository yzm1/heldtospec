"""A metric plugin that registers nothing must say so, loudly.

`discover_and_load_all_metrics` imports each `heldtospec.metrics` entry point
and then checks what appeared in the registry from that module:

    owned_names = sorted(
        name for name, meta in after.items()
        if _callable_origin(meta.callable)[0] == module_name
        or _callable_origin(meta.callable)[0].startswith(module_name + ".")
    )
    if not owned_names:
        raise PluginLoadError("... loaded without registering any metrics")

`==` becoming `!=` makes `owned_names` the metrics belonging to every *other*
module, which is never empty in a process with built-ins loaded. The guard
then cannot fire, and a plugin that imports cleanly and registers nothing --
a typo in a decorator, a module that returns early, an `__init__` that
forgets to import its submodule -- installs, loads, and reports success. The
user's config then names a metric that does not exist, and the failure
arrives later as an unknown-metric error pointing at their config rather than
at the plugin.

Mutation score for `metric_loader.py`: 25 of 32, and it stops there
deliberately. The seven survivors are argued rather than killed, which is a
different outcome from the rest of the table and worth stating plainly:

  * three guard branches whose entire body is a `logger.debug` or
    `logger.info` -- flipping them changes which runs emit a line and nothing
    else;
  * three (`_has_registered_metrics`, and the two `restore_cached_registration`
    clauses) choose between *restoring* a cached module's registrations and
    *reloading* the module. Both paths converge: measured over a full
    discover, clear-the-registry, rediscover cycle, the mutant and the
    original both end with the same 86 metrics. What the choice protects is
    object identity for re-exporting modules, which the
    `_restore_module_registrations` docstring explains and which no registry
    assertion can see.

A test that forced those three would be asserting an implementation strategy,
not a contract. Writing one would raise the number and hold nothing.

The malformed-`metric_packages` guard is here for the same reason: it is the
other place a broken extension is supposed to be named at load time rather
than blamed on the config that mentions it.
"""

from __future__ import annotations

import sys
import textwrap
from importlib.metadata import EntryPoint

import pytest

from heldtospec.errors import PluginLoadError
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.plugin_contract import DiscoveredPlugin


def write_module(tmp_path, name: str, body: str) -> None:
    """Create an importable module and put its directory on the path."""
    (tmp_path / f"{name}.py").write_text(textwrap.dedent(body), encoding="utf-8")
    if str(tmp_path) not in sys.path:
        sys.path.insert(0, str(tmp_path))
    sys.modules.pop(name, None)


def as_plugin(module_name: str) -> DiscoveredPlugin:
    entry_point = EntryPoint(
        name="probe_plugin", value=module_name, group="heldtospec.metrics"
    )
    return DiscoveredPlugin(
        group="heldtospec.metrics",
        name=entry_point.name,
        value=module_name,
        distribution="probe-plugin",
        distribution_version="1.0",
        heldtospec_requirement=None,
        entry_point=entry_point,
    )


@pytest.fixture
def load_with(monkeypatch, registry_cleanup):
    """Run discovery with exactly one fake entry point."""

    def run(module_name: str):
        monkeypatch.setattr(
            "heldtospec.metric_loader.discover_entry_points",
            lambda *args, **kwargs: (as_plugin(module_name),),
        )
        discover_and_load_all_metrics()

    yield run
    sys.path[:] = [entry for entry in sys.path if "pytest-of-" not in entry]


class TestAPluginThatRegistersNothing:
    def test_it_is_refused_by_name(self, tmp_path, load_with):
        write_module(
            tmp_path,
            "probe_registers_nothing",
            """
            # Imports cleanly. Registers nothing. The shape a decorator typo
            # or a forgotten submodule import produces.
            VERSION = "1.0"
            """,
        )

        with pytest.raises(PluginLoadError) as excinfo:
            load_with("probe_registers_nothing")

        message = str(excinfo.value)
        assert "without registering any metrics" in message, message
        assert "probe_plugin" in message, message

    def test_a_plugin_that_does_register_is_accepted(self, tmp_path, load_with):
        """The other half. Without it, "refused" could be true of every
        plugin, and the guard would be indiscriminate rather than correct.
        """
        write_module(
            tmp_path,
            "probe_registers_one",
            """
            import polars as pl

            from heldtospec.metric_result import MetricResult
            from heldtospec.registry import register


            @register(description="a probe metric")
            def probe_metric(df: pl.LazyFrame) -> MetricResult:
                return MetricResult(value=1.0)
            """,
        )

        load_with("probe_registers_one")

        from heldtospec.registry import _REGISTRY

        assert "probe_metric" in _REGISTRY

    def test_the_built_ins_do_not_count_as_the_plugins_own(self, tmp_path, load_with):
        """The case the comparison decides.

        Discovery runs with the built-in metrics already registered, so a
        check that counted *any* registered metric -- or every metric not from
        this module -- would find plenty and never fire. The plugin below
        registers nothing while eighty-odd built-ins are present, and it is
        still refused.
        """
        from heldtospec.registry import _REGISTRY

        write_module(
            tmp_path,
            "probe_registers_nothing_either",
            """
            NOTHING = True
            """,
        )

        with pytest.raises(PluginLoadError):
            load_with("probe_registers_nothing_either")

        assert len(_REGISTRY) > 50, (
            "the registry was empty, so this proves nothing about ownership"
        )


class TestAMalformedMetricPackagesEntry:
    """`metric_packages: [""]` is a config mistake, not a package to import.

    The guard is `if pkg_name and isinstance(pkg_name, str)`. Only the first
    half can decide anything: `RootConfig` types the field as `list[str]` and
    rejects a non-string before this runs, so `isinstance` is always true
    here. An empty string, though, validates fine and arrives.

    `and` becoming `or` sends it to `importlib.import_module("")`, which fails
    for reasons that have nothing to do with the user's mistake -- and under
    `strict=True` that failure is raised rather than described. The warning
    names the entry instead.
    """

    def test_an_empty_entry_is_warned_about_and_not_imported(
        self, monkeypatch, registry_cleanup, caplog
    ):
        import logging

        from heldtospec.config.models import RootConfig

        monkeypatch.setattr(
            "heldtospec.metric_loader.discover_entry_points",
            lambda *args, **kwargs: (),
        )
        config = RootConfig.model_validate(
            {"sources": [], "validate": [], "metric_packages": [""]}
        )

        with caplog.at_level(logging.WARNING, logger="heldtospec"):
            discover_and_load_all_metrics(current_config=config)

        assert "Invalid package name" in caplog.text, caplog.text

    def test_a_real_package_name_is_loaded(
        self, tmp_path, monkeypatch, registry_cleanup
    ):
        """The other half, so "warned about" is about the empty entry."""
        from heldtospec.config.models import RootConfig
        from heldtospec.registry import _REGISTRY

        write_module(
            tmp_path,
            "probe_from_config",
            """
            import polars as pl

            from heldtospec.metric_result import MetricResult
            from heldtospec.registry import register


            @register(description="configured probe")
            def configured_probe(df: pl.LazyFrame) -> MetricResult:
                return MetricResult(value=1.0)
            """,
        )
        monkeypatch.setattr(
            "heldtospec.metric_loader.discover_entry_points",
            lambda *args, **kwargs: (),
        )
        config = RootConfig.model_validate(
            {
                "sources": [],
                "validate": [],
                "metric_packages": ["probe_from_config"],
            }
        )

        discover_and_load_all_metrics(current_config=config)

        assert "configured_probe" in _REGISTRY
