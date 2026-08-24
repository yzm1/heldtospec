from unittest.mock import Mock, patch

import polars as pl
import pytest

from quivra.config import FileSource
from quivra.ingest import loaders
from quivra.ingest.plugins import GenericFilePlugin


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
    mock_ep = Mock()
    mock_ep.name = "custom"
    mock_ep.load.return_value = lambda x: pl.LazyFrame({"a": [1]})

    with patch("quivra.ingest.loaders.entry_points", return_value=[mock_ep]):
        loader = loaders.get_loader(".custom")

        assert loader is not None
        assert ".custom" in loaders._LOADER_REGISTRY
        assert loaders._PLUGINS_LOADED is True

        # Verify the loaded function works
        df = loader("dummy_path").collect()
        assert df.shape == (1, 1)
        assert df["a"][0] == 1


def test_load_plugins_error_handling():
    """Test that plugin loading failures are handled gracefully."""
    mock_ep_good = Mock()
    mock_ep_good.name = "good"
    mock_ep_good.load.return_value = lambda x: x

    mock_ep_bad = Mock()
    mock_ep_bad.name = "bad"
    mock_ep_bad.load.side_effect = ImportError("Missing dependency")

    with patch(
        "quivra.ingest.loaders.entry_points", return_value=[mock_ep_good, mock_ep_bad]
    ):
        with patch("quivra.ingest.loaders.logger") as mock_logger:
            loaders.load_plugins()

            assert ".good" in loaders._LOADER_REGISTRY
            assert ".bad" not in loaders._LOADER_REGISTRY

            # Verify warning was logged
            mock_logger.warning.assert_called()
            args, _ = mock_logger.warning.call_args
            assert "Failed to load plugin '%s'" in args[0]
            assert "bad" in args[1]


def test_generic_file_plugin_supports_legacy_path_only_loaders():
    def path_only_loader(path):
        return pl.LazyFrame({"path": [path]})

    source = FileSource(alias="input", path="data.custom", cols=["path"])
    with patch("quivra.ingest.plugins.get_loader", return_value=path_only_loader):
        result = GenericFilePlugin().load(source).collect()

    assert result["path"].to_list() == ["data.custom"]


def test_generic_file_plugin_does_not_retry_an_internal_type_error():
    calls = []

    def broken_loader(path, columns=None):
        calls.append((path, columns))
        raise TypeError("loader implementation failed")

    source = FileSource(alias="input", path="data.custom", cols=["id"])
    with patch("quivra.ingest.plugins.get_loader", return_value=broken_loader):
        with pytest.raises(TypeError, match="loader implementation failed"):
            GenericFilePlugin().load(source)

    assert calls == [("data.custom", ("id",))]
