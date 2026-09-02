"""An installed loader plugin must be visible before anything looks it up.

`list_supported_extensions()` read the loader registry directly and ran
discovery only for the data-source side. An extension registered through a
`heldtospec.loaders` entry point was therefore missing until something else in the
process happened to call `get_loader`, which does discover:

    before any loader lookup: '.xyz' listed: False
    get_loader('.xyz') resolves: True
    after the lookup:  '.xyz' listed: True

So the answer depended on call order, and `heldtospec plugins list` - the command a
plugin author runs to check their work - reported the loader as absent when it
had registered correctly. Found by generating a project with
`heldtospec create-plugin`, installing it, and asking whether all three of its
declared plugins were discovered. Two were.

The entry point is registered directly here rather than by installing a
distribution, so the test needs no packaging step; what it pins is that
listing performs discovery rather than assuming somebody else already did.
"""

import pytest

from heldtospec.ingest import loaders as loader_module


@pytest.fixture
def a_loader_only_discovery_can_find(monkeypatch):
    """A loader that exists solely as an entry point, as a real plugin does.

    An earlier version of this fixture wrote straight into `_LOADER_REGISTRY`.
    That made the test vacuous: the pre-fix code read that dict directly, so
    the extension was listed whether or not discovery ever ran. The bug is
    about entry points, so the fixture has to use one.
    """
    import polars as pl

    def read_fictional(path: str) -> pl.LazyFrame:  # pragma: no cover - not run
        return pl.LazyFrame()

    class _FakeEntryPoint:
        name = ".xyz"
        group = "heldtospec.loaders"
        value = "fictional.module:read_fictional"
        identity = "fictional-plugin==0.0.0"

        def load(self):
            return read_fictional

    monkeypatch.setattr(
        loader_module,
        "discover_entry_points",
        lambda group, **kwargs: (
            [_FakeEntryPoint()] if group == "heldtospec.loaders" else []
        ),
    )
    monkeypatch.setattr(loader_module, "_PLUGINS_LOADED", False)
    monkeypatch.setattr(
        loader_module, "_LOADER_REGISTRY", dict(loader_module._LOADER_REGISTRY)
    )
    return ".xyz"


def test_the_extension_is_listed_without_a_prior_lookup(
    a_loader_only_discovery_can_find,
):
    from heldtospec.ingest import list_supported_extensions

    assert a_loader_only_discovery_can_find in list_supported_extensions()


def test_listing_performs_discovery(monkeypatch):
    """The mechanism, not just the outcome: listing must ask.

    Asserting only on the extension above would still pass if discovery ran
    for some unrelated reason.
    """
    called = []
    monkeypatch.setattr(loader_module, "_PLUGINS_LOADED", False)
    monkeypatch.setattr(
        loader_module, "load_plugins", lambda *a, **k: called.append(True)
    )

    loader_module.list_supported_extensions()
    assert called, "list_supported_extensions() did not run loader discovery"


def test_the_builtin_extensions_are_still_there():
    """Guard: a discovery call that raised or cleared the registry would make
    the assertions above pass on an empty list."""
    from heldtospec.ingest import list_supported_extensions

    extensions = list_supported_extensions()
    assert {".csv", ".parquet", ".json"} <= set(extensions)
    assert len(extensions) >= 20
