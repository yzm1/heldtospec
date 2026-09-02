"""Every data-source plugin must be importable from `heldtospec.ingest`.

`DuckDBFilePlugin` was the one plugin of eight that `ingest/__init__.py` never
re-exported: it was registered and worked through `load_source`, but

    from heldtospec.ingest import DuckDBFilePlugin

raised ImportError while all seven of its siblings imported fine. Nothing
referenced it, so nothing noticed.

The list is re-derived from `plugins.py` rather than written out here, so a
ninth plugin that is added without being exported fails this test instead of
repeating the omission silently.
"""

import heldtospec.ingest as ingest
import heldtospec.ingest.plugins as plugins


def _defined_plugins() -> set[str]:
    """Concrete plugin classes declared in `plugins.py`.

    Identified structurally - a class implementing the `DataSourcePlugin`
    protocol - so the set tracks the module instead of a hand-kept list.
    """
    return {
        name
        for name in dir(plugins)
        if name.endswith("Plugin")
        and isinstance(getattr(plugins, name), type)
        and hasattr(getattr(plugins, name), "can_handle")
        and hasattr(getattr(plugins, name), "load")
    }


def test_every_plugin_is_exported_from_the_package() -> None:
    defined = _defined_plugins()
    assert "DuckDBFilePlugin" in defined, "sanity: the regression case still exists"

    missing = sorted(defined - set(ingest.__all__))
    assert not missing, (
        f"plugins declared in plugins.py but absent from heldtospec.ingest.__all__: {missing}"
    )


def test_every_exported_plugin_name_actually_resolves() -> None:
    """`__all__` entries must be importable - a listed-but-absent name is worse
    than an omission, because `from heldtospec.ingest import *` then raises."""
    defined = _defined_plugins()
    # Without this, a broken detector returning nothing would make the loop
    # below iterate zero times and the test pass having checked nothing. The
    # sibling test happens to guard the same premise, but a test that is only
    # meaningful because of another test is one edit away from being hollow.
    assert len(defined) >= 8, f"the plugin detector found only {sorted(defined)}"

    for name in defined:
        assert getattr(ingest, name, None) is getattr(plugins, name)
