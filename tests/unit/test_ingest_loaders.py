from unittest.mock import Mock, patch

import polars as pl
import pytest

from heldtospec.config import FileSource
from heldtospec.errors import PluginLoadError
from heldtospec.ingest import loaders
from heldtospec.ingest.plugins import GenericFilePlugin
from heldtospec.plugin_contract import DiscoveredPlugin


def _plugin(name, loaded=None, error=None):
    entry_point = Mock()
    entry_point.load.return_value = loaded
    if error is not None:
        entry_point.load.side_effect = error
    return DiscoveredPlugin(
        group="heldtospec.loaders",
        name=name,
        value=f"test:{name}",
        distribution="test-plugin",
        distribution_version="1.0",
        heldtospec_requirement="heldtospec>=0.3,<0.4",
        entry_point=entry_point,
    )


@pytest.fixture(autouse=True)
def reset_registry():
    """Reset the registry and plugins loaded flag before each test."""
    # Save original state
    original_registry = loaders._LOADER_REGISTRY.copy()
    original_loaded = loaders._PLUGINS_LOADED

    # Clear for test
    loaders._LOADER_REGISTRY.clear()
    loaders._PLUGINS_LOADED = False

    yield

    # Restore original state
    loaders._LOADER_REGISTRY.clear()
    loaders._LOADER_REGISTRY.update(original_registry)
    loaders._PLUGINS_LOADED = original_loaded


def test_register_loader_decorator():
    """Test that the decorator registers functions correctly."""

    @loaders.register_loader([".test", "TEST2"])
    def dummy_loader(path):
        return pl.LazyFrame()

    assert ".test" in loaders._LOADER_REGISTRY
    assert ".test2" in loaders._LOADER_REGISTRY
    assert loaders._LOADER_REGISTRY[".test"] == dummy_loader
    assert loaders._LOADER_REGISTRY[".test2"] == dummy_loader


def test_get_loader_builtins():
    """Test retrieving built-in loaders."""
    # Manually register mocks for built-ins since module reloading is tricky
    mock_csv = Mock()
    mock_parquet = Mock()

    loaders._LOADER_REGISTRY[".csv"] = mock_csv
    loaders._LOADER_REGISTRY[".parquet"] = mock_parquet
    loaders._PLUGINS_LOADED = True

    loader = loaders.get_loader(".csv")
    assert loader is mock_csv

    loader = loaders.get_loader(".parquet")
    assert loader is mock_parquet


def test_load_plugins():
    """Test dynamic plugin loading via entry points."""
    plugin = _plugin("custom", loaded=lambda x: pl.LazyFrame({"a": [1]}))

    with patch(
        "heldtospec.ingest.loaders.discover_entry_points", return_value=(plugin,)
    ):
        loader = loaders.get_loader(".custom")

        assert loader is not None
        assert ".custom" in loaders._LOADER_REGISTRY
        assert loaders._PLUGINS_LOADED is True

        # Verify the loaded function works
        df = loader("dummy_path").collect()
        assert df.shape == (1, 1)
        assert df["a"][0] == 1


def test_load_plugins_fail_closed_on_a_broken_plugin():
    """A broken installed plugin cannot be silently omitted."""
    good = _plugin("good", loaded=lambda x: x)
    bad = _plugin("bad", error=ImportError("Missing dependency"))

    with patch(
        "heldtospec.ingest.loaders.discover_entry_points", return_value=(good, bad)
    ):
        with pytest.raises(PluginLoadError, match="bad.*Missing dependency"):
            loaders.load_plugins()

    assert ".good" in loaders._LOADER_REGISTRY
    assert ".bad" not in loaders._LOADER_REGISTRY
    assert loaders._PLUGINS_LOADED is False


def test_generic_file_plugin_supports_legacy_path_only_loaders():
    def path_only_loader(path):
        return pl.LazyFrame({"path": [path]})

    source = FileSource(alias="input", path="data.custom", cols=["path"])
    with patch("heldtospec.ingest.plugins.get_loader", return_value=path_only_loader):
        result = GenericFilePlugin().load(source).collect()

    assert result["path"].to_list() == ["data.custom"]


def test_generic_file_plugin_does_not_retry_an_internal_type_error():
    calls = []

    def broken_loader(path, columns=None):
        calls.append((path, columns))
        raise TypeError("loader implementation failed")

    source = FileSource(alias="input", path="data.custom", cols=["id"])
    with patch("heldtospec.ingest.plugins.get_loader", return_value=broken_loader):
        with pytest.raises(TypeError, match="loader implementation failed"):
            GenericFilePlugin().load(source)

    assert calls == [("data.custom", ("id",))]
