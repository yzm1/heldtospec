# tests/unit/test_metric_loader.py
import importlib
import logging  # Import logging
import sys
from importlib.metadata import EntryPoint
from pathlib import Path
from unittest import mock

import pytest

from quivra import registry
from quivra.config import RootConfig
from quivra.log import logger  # Import logger if needed for checks
from quivra.metric_loader import (
    _load_metrics_from_package_or_module,
    discover_and_load_all_metrics,
)


# Fixture to clear registry before each test
@pytest.fixture(autouse=True)
def clear_registry_fixture():
    registry._REGISTRY.clear()
    print("[Unit Fixture] Registry cleared.")
    yield
    registry._REGISTRY.clear()
    print("[Unit Fixture] Registry cleared after test.")


# Shared fixture to set up dummy packages and mock entry points
@pytest.fixture
def setup_test_environment_unit(tmp_path_factory, monkeypatch):
    """
    Sets up dummy core ('src/metrics') and plugin packages, adds paths,
    and mocks entry points FOR UNIT TESTS of the loader.
    """
    test_env_dir = tmp_path_factory.mktemp(
        "quivra_unit_test_env_v10"
    )  # Incremented version
    src_dir = test_env_dir / "src"

    # Dummy BUILT-IN metrics package structure (src/metrics/core_metric_def.py)
    core_metrics_pkg_dir = src_dir / "metrics"
    core_metrics_pkg_dir.mkdir(parents=True, exist_ok=True)
    (core_metrics_pkg_dir / "__init__.py").touch()
    (core_metrics_pkg_dir / "core_metric_def.py").write_text("""
import polars as pl
from quivra.registry import register
print(f"[Import Time] Registering MyCoreTestMetric from {__file__}")
@register
class MyCoreTestMetric:
    name = "my_core_test_metric"
    def __call__(self, df): return "core_works"
""")
    # Add another file to test walking
    (core_metrics_pkg_dir / "another_core_metric.py").write_text("""
from quivra.registry import register
print(f"[Import Time] Registering another_metric_func from {__file__}")
@register
def another_metric_func(df): pass
another_metric_func.name = "another_core"
""")

    # Dummy plugin package
    plugin_pkg_dir = test_env_dir / "plugins_for_test_v5"  # New name
    plugin_pkg_dir.mkdir(parents=True, exist_ok=True)
    (plugin_pkg_dir / "__init__.py").touch()
    (plugin_pkg_dir / "sample_plugin_metric_module.py").write_text("""
import polars as pl
from quivra.registry import register
print(f"[Import Time] Registering TestPluginMetric from {__file__}")
@register
class TestPluginMetric:
    name = "metric_from_test_plugin"
    def __call__(self, df): return "plugin_works"
""")

    # Add paths to sys.path SO IMPORTS WORK
    # Prepending ensures these are found first
    monkeypatch.syspath_prepend(str(src_dir))
    monkeypatch.syspath_prepend(str(test_env_dir))
    print(f"[Unit Fixture] Prepended to sys.path: {src_dir}, {test_env_dir}")
    print(f"[Unit Fixture] Current sys.path: {sys.path}")

    # Mock entry points
    def mock_eps_func():
        plugin_module_path = (
            "plugins_for_test_v5.sample_plugin_metric_module"  # Use correct version
        )
        ep = EntryPoint(
            name="test_plugin", value=plugin_module_path, group="quivra.metrics"
        )

        class MockSelectableEp:
            def select(self, group):
                return [ep] if group == "quivra.metrics" else []

            def get(self, group, default=None):
                return (
                    [ep]
                    if group == "quivra.metrics"
                    else (default if default is not None else [])
                )

        print("[Unit Fixture] Mock entry points created.")
        return MockSelectableEp()

    monkeypatch.setattr("quivra.metric_loader.importlib_entry_points", mock_eps_func)

    # Patch Path(__file__).parent logic in the loader to point to our dummy src dir
    # This ensures the built-in loader finds the dummy 'metrics' package correctly
    # We need to patch Path inside the metric_loader module specifically
    mock_loader_path = mock.MagicMock(spec=Path)
    mock_loader_path.parent = src_dir  # Point to the dummy src dir
    # When Path is called with '__file__', return our mock pointing to the dummy src
    # Otherwise, return the real Path object
    original_path = Path

    def mock_path_init(p):
        if p == "__file__":
            return mock_loader_path
        return original_path(p)

    monkeypatch.setattr("quivra.metric_loader.Path", mock_path_init)
    print(f"[Unit Fixture] Patched Path(__file__).parent to return: {src_dir}")

    yield test_env_dir  # Let the test run

    # Teardown (sys.path handled by monkeypatch)
    print("[Unit Fixture] Teardown complete.")


# --- Unit Tests for metric_loader ---


def test_discover_and_load_all_metrics_with_entry_points(setup_test_environment_unit):
    """
    Tests that discover function finds metrics from dummy core and plugin packages.
    """
    print("\n--- Running test_discover_and_load_all_metrics_with_entry_points ---")
    discover_and_load_all_metrics()  # This should trigger imports and registration

    registered_metrics = registry.get_all_metrics()
    print(f"Registered metrics after discovery: {list(registered_metrics.keys())}")
    assert "my_core_test_metric" in registered_metrics, (
        "Core metric 'my_core_test_metric' missing."
    )
    assert "another_core" in registered_metrics, "Core metric 'another_core' missing."
    assert "metric_from_test_plugin" in registered_metrics, (
        "Plugin metric 'metric_from_test_plugin' missing."
    )
    # Test callables
    assert registered_metrics["my_core_test_metric"](None) == "core_works"
    assert registered_metrics["metric_from_test_plugin"](None) == "plugin_works"
    print("--- Test Passed ---")


def test_load_metrics_from_package_or_module_direct_plugin(tmp_path, monkeypatch):
    """Tests the helper directly for loading the plugin module (no fixture)."""
    print("\n--- Running test_load_metrics_from_package_or_module_direct_plugin ---")
    plugin_pkg_dir = tmp_path / "plugins_for_test_direct_v7"  # New name
    plugin_pkg_dir.mkdir(parents=True, exist_ok=True)
    (plugin_pkg_dir / "__init__.py").touch()
    (plugin_pkg_dir / "sample_plugin_metric_module.py").write_text("""
import polars as pl; from quivra.registry import register
@register
class DirectLoadPluginMetric:
    name = "direct_load_plugin"
    def __call__(self, df): return "direct_plugin_works"
print("DEBUG: Direct plugin module executed")
""")
    monkeypatch.syspath_prepend(str(tmp_path))
    print(f"Added to sys.path: {tmp_path}")

    _load_metrics_from_package_or_module(
        "plugins_for_test_direct_v7.sample_plugin_metric_module"  # Use correct version
    )

    registered_metrics = registry.get_all_metrics()
    print(f"Registered metrics: {list(registered_metrics.keys())}")
    assert "direct_load_plugin" in registered_metrics
    assert registered_metrics["direct_load_plugin"](None) == "direct_plugin_works"
    print("--- Test Passed ---")


def test_load_metrics_from_package_or_module_direct_core(tmp_path, monkeypatch):
    """Tests the helper directly for loading a dummy core metrics package."""
    print("\n--- Running test_load_metrics_from_package_or_module_direct_core ---")
    metrics_pkg_dir = tmp_path / "metrics_direct_core_v2"  # Use unique name
    metrics_pkg_dir.mkdir(parents=True, exist_ok=True)
    (metrics_pkg_dir / "__init__.py").touch()
    (metrics_pkg_dir / "core_metric_def.py").write_text("""
import polars as pl; from quivra.registry import register
@register
class DirectLoadCoreMetric:
    name = "direct_load_core"
    def __call__(self, df): return "direct_core_works"
print("DEBUG: Direct core metric module executed")
""")
    monkeypatch.syspath_prepend(str(tmp_path))
    print(f"Added to sys.path: {tmp_path}")

    # Load the specific package we created
    # Pass the explicit path to walk_packages via the helper
    _load_metrics_from_package_or_module(
        "metrics_direct_core_v2", [str(metrics_pkg_dir)]
    )

    registered_metrics = registry.get_all_metrics()
    print(f"Registered metrics: {list(registered_metrics.keys())}")
    assert "direct_load_core" in registered_metrics
    assert registered_metrics["direct_load_core"](None) == "direct_core_works"
    print("--- Test Passed ---")


def test_load_metrics_from_configured_packages(setup_test_environment_unit):
    """
    Tests loading metrics from packages specified in RootConfig,
    in addition to core and entry point metrics found by the main discovery.
    """
    print("\n--- Running test_load_metrics_from_configured_packages ---")
    # This test relies on the setup_test_environment_unit fixture for core/plugin setup
    # Create the config-specific plugin structure
    config_plugin_dir = (
        setup_test_environment_unit / "config_specific_plugin_v5"
    )  # New name
    config_plugin_dir.mkdir(parents=True, exist_ok=True)
    (config_plugin_dir / "__init__.py").touch()
    (config_plugin_dir / "config_metrics.py").write_text("""
import polars as pl
from quivra.registry import register
@register
class ConfigLoadedMetric:
    name = "config_loaded_metric"
    def __call__(self, df): return "config_plugin_works"
print("DEBUG: Config specific metric module executed")
""")

    # Define the config object specifying the extra package/module
    config = RootConfig(
        metric_packages=["config_specific_plugin_v5.config_metrics"]
    )  # Use correct version

    # Run the main discovery function, passing the config
    discover_and_load_all_metrics(current_config=config)

    registered_metrics = registry.get_all_metrics()
    print(f"Registered metrics after discovery: {list(registered_metrics.keys())}")
    # Check for metrics from all sources: built-in, entry point, config
    assert "my_core_test_metric" in registered_metrics, "Core metric missing"
    assert "another_core" in registered_metrics, "Another core metric missing"
    assert "metric_from_test_plugin" in registered_metrics, (
        "Entry point plugin metric missing"
    )
    assert "config_loaded_metric" in registered_metrics, (
        "Config-specified metric missing"
    )
    # Test callable from config-loaded metric
    assert registered_metrics["config_loaded_metric"](None) == "config_plugin_works"
    print("--- Test Passed ---")


def test_load_non_existent_module_gracefully(caplog):
    print("\n--- Running test_load_non_existent_module_gracefully ---")
    with caplog.at_level(logging.WARNING):
        _load_metrics_from_package_or_module("non_existent_package.non_existent_module")
    assert (
        "Metrics package/module 'non_existent_package.non_existent_module' not found"
        in caplog.text
    )
    print("--- Test Passed ---")


def test_discover_no_metrics_found(monkeypatch, caplog):
    """Tests scenario where no metrics are found at all (mocking needed)."""
    print("\n--- Running test_discover_no_metrics_found ---")
    # Mock importlib.import_module to fail for 'metrics'
    original_import = importlib.import_module

    def mock_import_module(name, *args, **kwargs):
        if name == "metrics":
            print(f"Mocking import failure for: {name}")
            raise ModuleNotFoundError(f"No module named '{name}' for test")
        print(f"Allowing import for: {name}")
        # Ensure we call the original import correctly
        return original_import(name)  # Pass only name if no args/kwargs needed

    monkeypatch.setattr("importlib.import_module", mock_import_module)

    # Mock entry points to return nothing
    monkeypatch.setattr(
        "quivra.metric_loader.importlib_entry_points",
        mock.MagicMock(
            return_value=mock.MagicMock(select=mock.MagicMock(return_value=[]))
        ),
    )
    # Ensure Path patch doesn't interfere if built-ins are mocked out
    monkeypatch.setattr("quivra.metric_loader.Path", Path)

    with caplog.at_level(logging.INFO):
        discover_and_load_all_metrics()

    print(f"Registered metrics: {list(registry.get_all_metrics().keys())}")
    print(f"Logs: {caplog.text}")
    assert registry.get_all_metrics() == {}
    assert "No metrics registered after all loading attempts" in caplog.text
    assert (
        "Could not import the built-in 'metrics' package" in caplog.text
    )  # Check for error log
    print("--- Test Passed ---")
