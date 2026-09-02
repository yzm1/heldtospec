# tests/unit/test_metric_loader.py
import importlib
import logging
import sys
from importlib.metadata import EntryPoint
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock

import pytest

from heldtospec import registry
from heldtospec.config import RootConfig
from heldtospec.errors import PluginLoadError, PluginRegistrationError
from heldtospec.metric_loader import (
    _load_metrics_from_package_or_module,
    _optional_dependency,
    _walk_metric_package,
    discover_and_load_all_metrics,
)
from heldtospec.plugin_contract import DiscoveredPlugin


@pytest.fixture(autouse=True)
def clear_registry_fixture():
    """Isolate the registry and sys.modules, then restore both.

    `sys.modules` was already being restored; the registry was not. That
    combination is the worst of both: the loader sees the modules back in
    `sys.modules` and skips re-importing them, so the metrics their
    `@register` decorators would have re-registered never come back.
    """
    original_modules = sys.modules.copy()
    saved_registry = registry._REGISTRY.copy()
    registry._REGISTRY.clear()
    yield
    registry._REGISTRY.clear()
    registry._REGISTRY.update(saved_registry)
    # Restore only modules this test module owns. Clearing all of sys.modules
    # unloads native extensions such as NumPy, which CPython cannot safely load
    # a second time in the same process.
    owned_prefixes = (
        "heldtospec.metrics",
        "my_loader_test_plugin",
        "direct_load_pkg_v2",
        "collision_plugin",
    )
    for name in list(sys.modules):
        if name.startswith(owned_prefixes) and name not in original_modules:
            sys.modules.pop(name, None)
    for name, module in original_modules.items():
        if name.startswith(owned_prefixes):
            sys.modules[name] = module


@pytest.fixture
def setup_test_environment_for_loader(tmp_path_factory, monkeypatch):
    test_env_dir = tmp_path_factory.mktemp("heldtospec_loader_env_v2")
    src_dir = test_env_dir / "src_dummy_metrics"

    core_metrics_pkg_dir = src_dir / "metrics"  # This is the dummy 'metrics' package
    core_metrics_pkg_dir.mkdir(parents=True, exist_ok=True)
    (core_metrics_pkg_dir / "__init__.py").write_text("# Dummy core metrics __init__")
    (core_metrics_pkg_dir / "core_defs.py").write_text(
        """
from heldtospec.registry import register
from heldtospec.capabilities import ScopeCapability
@register
class CoreMetricInLoaderTest: # Changed name for clarity
    name = "core_metric_loader_test_v2"
    requires_capabilities = {ScopeCapability.PROVIDES_FULL_DATASOURCE}
    def __call__(self, df): return "core_loader_v2_works"
"""
    )

    plugin_pkg_dir = test_env_dir / "my_loader_test_plugin"
    plugin_pkg_dir.mkdir(parents=True, exist_ok=True)
    (plugin_pkg_dir / "__init__.py").write_text(
        "# Dummy plugin __init__ for loader test"
    )
    (plugin_pkg_dir / "plugin_metric_defs.py").write_text(
        """
from heldtospec.registry import register
from heldtospec.capabilities import ScopeCapability
@register
class PluginMetricInLoaderTest: # Changed name
    name = "plugin_metric_loader_test_v2"
    requires_capabilities = {ScopeCapability.ITERATES_OVER_COLUMNS}
    def __call__(self, df): return "plugin_loader_v2_works"
"""
    )

    monkeypatch.syspath_prepend(str(src_dir))  # For 'import heldtospec.metrics'
    monkeypatch.syspath_prepend(str(test_env_dir))  # For 'import my_loader_test_plugin'

    def mock_discovery(*args, **kwargs):
        ep = EntryPoint(
            name="loader_test_plugin_ep",
            value="my_loader_test_plugin.plugin_metric_defs",
            group="heldtospec.metrics",
        )
        return (
            DiscoveredPlugin(
                group="heldtospec.metrics",
                name=ep.name,
                value=ep.value,
                distribution="test-plugin",
                distribution_version="1.0",
                heldtospec_requirement="heldtospec>=0.3,<0.4",
                entry_point=ep,
            ),
        )

    monkeypatch.setattr(
        "heldtospec.metric_loader.discover_entry_points", mock_discovery
    )

    # Ensure dummy 'metrics' is freshly importable if a real one was cached
    if "metrics" in sys.modules and str(src_dir / "metrics") not in str(
        getattr(sys.modules["metrics"], "__path__", [""])[0]
    ):
        del sys.modules["metrics"]

    return {
        "core_path": core_metrics_pkg_dir,
        "plugin_module_path": "my_loader_test_plugin.plugin_metric_defs",
    }


# @pytest.mark.skip(
#     reason="Complex mocking of walk_packages. Covered by CLI/integration."
# )
def test_discover_and_load_all_metrics_full_flow(
    setup_test_environment_for_loader, caplog, monkeypatch
):
    caplog.set_level(logging.DEBUG, logger="heldtospec")
    env_details = setup_test_environment_for_loader
    config = RootConfig(metric_packages=[env_details["plugin_module_path"]])

    # Built-ins live at the dotted name heldtospec.metrics, so the loader walks the
    # override path with a "heldtospec.metrics." prefix. Point the real package's
    # __path__ at the dummy directory so those submodules actually resolve.
    import heldtospec.metrics as builtin_metrics_pkg

    monkeypatch.setattr(
        builtin_metrics_pkg, "__path__", [str(env_details["core_path"])]
    )

    discover_and_load_all_metrics(
        current_config=config, builtin_path_override=env_details["core_path"]
    )
    registered = registry.get_all_metrics()
    assert "core_metric_loader_test_v2" in registered
    assert "plugin_metric_loader_test_v2" in registered
    assert len(registered) >= 2


def test_discovery_restores_metrics_from_cached_builtin_modules():
    """Clearing the registry must not make cached imports undiscoverable."""
    import heldtospec.metrics  # noqa: F401 - populate the import cache first

    registry.clear_registry()
    assert "heldtospec.metrics.basic_stats" in sys.modules
    assert registry.get_all_metrics() == {}

    discover_and_load_all_metrics()

    registered = registry.get_all_metrics()
    assert "row_count" in registered
    assert len(registered) >= 80


def test_load_metrics_from_package_or_module_direct(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger="heldtospec")
    metric_module_dir = tmp_path / "direct_load_pkg_v2"
    metric_module_dir.mkdir()
    (metric_module_dir / "__init__.py").touch()
    (metric_module_dir / "defs.py").write_text(
        """
from heldtospec.registry import register
@register
class DirectMetricV2:
    name = "direct_metric_test_v2"
    def __call__(self, df): return "direct_v2_works"
"""
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    _load_metrics_from_package_or_module("direct_load_pkg_v2.defs")
    assert "direct_metric_test_v2" in registry.get_all_metrics()


def test_load_non_existent_module_gracefully(caplog):
    caplog.set_level(logging.WARNING, logger="heldtospec.metric_loader")
    _load_metrics_from_package_or_module("non.existent.module.v2")
    assert "Metrics package/module 'non.existent.module.v2' not found" in caplog.text


def test_discover_no_metrics_found_robust(monkeypatch, caplog, tmp_path):
    caplog.set_level(logging.INFO, logger="heldtospec.metric_loader")
    monkeypatch.setattr(
        "heldtospec.metric_loader.discover_entry_points", lambda *args, **kwargs: ()
    )

    # Use lambda with underscore for unused arguments to satisfy Ruff ARG005
    monkeypatch.setattr(
        "heldtospec.metric_loader.pkgutil.walk_packages",
        lambda path, prefix="", onerror=None: iter([]),
    )
    dummy_empty_metrics_dir = tmp_path / "dummy_empty_metrics_v2"
    dummy_empty_metrics_dir.mkdir(exist_ok=True)
    (dummy_empty_metrics_dir / "__init__.py").touch()
    discover_and_load_all_metrics(
        current_config=RootConfig(), builtin_path_override=dummy_empty_metrics_dir
    )
    assert registry.get_all_metrics() == {}
    assert "No metrics registered after all loading attempts" in caplog.text


def test_metric_plugin_cannot_replace_a_registered_name_by_default(
    tmp_path, monkeypatch
):
    @registry.register
    def claimed_name(_frame):
        return "original"

    plugin_dir = tmp_path / "collision_plugin"
    plugin_dir.mkdir()
    (plugin_dir / "__init__.py").write_text("")
    (plugin_dir / "metrics.py").write_text(
        "from heldtospec.registry import register\n"
        "@register\n"
        "def claimed_name(frame): return 'replacement'\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    ep = EntryPoint(
        name="collision",
        value="collision_plugin.metrics",
        group="heldtospec.metrics",
    )
    plugin = DiscoveredPlugin(
        group="heldtospec.metrics",
        name=ep.name,
        value=ep.value,
        distribution="collision-plugin",
        distribution_version="1.0",
        heldtospec_requirement="heldtospec>=0.3,<0.4",
        entry_point=ep,
    )
    monkeypatch.setattr(
        "heldtospec.metric_loader.discover_entry_points",
        lambda *args, **kwargs: (plugin,),
    )
    empty_builtin_path = tmp_path / "empty_builtin"
    empty_builtin_path.mkdir()

    with pytest.raises(PluginRegistrationError, match="claimed_name"):
        discover_and_load_all_metrics(builtin_path_override=empty_builtin_path)

    assert registry.metric("claimed_name")(None) == "original"


@pytest.mark.parametrize(
    ("message", "dependency"),
    [
        ("No module named 'sklearn'", "scikit-learn (install packages/heldtospec-ml)"),
        (
            "No module named 'openai'",
            "openai (install packages/heldtospec-llm[openai])",
        ),
        ("No module named 'ordinary_dependency'", None),
    ],
)
def test_optional_dependency_errors_have_actionable_install_hints(message, dependency):
    assert _optional_dependency(ImportError(message)) == dependency


def test_package_walk_skips_packages_and_tolerates_optional_import_failures(
    monkeypatch, caplog
):
    imported = ModuleType("plugin")
    modules = [
        SimpleNamespace(name="plugin.subpackage", ispkg=True),
        SimpleNamespace(name="plugin.ml_metric", ispkg=False),
        SimpleNamespace(name="plugin.good_metric", ispkg=False),
    ]
    monkeypatch.setattr(
        "heldtospec.metric_loader.pkgutil.walk_packages", lambda **_kwargs: modules
    )
    load = MagicMock(side_effect=[ImportError("No module named 'sklearn'"), None])
    monkeypatch.setattr("heldtospec.metric_loader._import_metric_module", load)

    _walk_metric_package("plugin", imported, ["plugin"], set(), False, strict=False)

    assert "scikit-learn" in caplog.text
    assert [call.args[0] for call in load.call_args_list] == [
        "plugin.ml_metric",
        "plugin.good_metric",
    ]


@pytest.mark.parametrize(
    "failure",
    [ImportError("broken dependency"), RuntimeError("registration failed")],
)
def test_strict_package_walk_translates_import_and_registration_failures(
    monkeypatch, failure
):
    imported = ModuleType("plugin")
    monkeypatch.setattr(
        "heldtospec.metric_loader.pkgutil.walk_packages",
        lambda **_kwargs: [SimpleNamespace(name="plugin.metric", ispkg=False)],
    )
    monkeypatch.setattr(
        "heldtospec.metric_loader._import_metric_module", MagicMock(side_effect=failure)
    )

    with pytest.raises(PluginLoadError, match="plugin.metric"):
        _walk_metric_package("plugin", imported, ["plugin"], set(), False, strict=True)


def test_cached_plain_module_restores_registration_without_package_walk(monkeypatch):
    module_name = "cached_plain_metric"
    module = ModuleType(module_name)
    monkeypatch.setitem(sys.modules, module_name, module)
    monkeypatch.setattr(
        "heldtospec.metric_loader._has_registered_metrics", lambda _name: False
    )
    restore = MagicMock()
    monkeypatch.setattr("heldtospec.metric_loader._restore_or_reload", restore)

    # Replace the `importlib` *binding inside metric_loader*, not
    # `importlib.import_module` itself.
    #
    # `heldtospec.metric_loader.importlib` is the one shared `importlib` module
    # object, so patching its `import_module` attribute swaps the function
    # process-wide - including for pytest's own monkeypatch machinery. The next
    # `setattr` then resolved "heldtospec" through the stub, got this test's fake
    # module back, and failed with
    #   AttributeError: 'module' object at heldtospec.metric_loader
    #                   has no attribute 'metric_loader'
    # which reads as a problem with metric_loader and is really this test
    # sawing off the branch it is sitting on. Patching the attribute on the
    # module under test confines the stub to it, and is order-independent.
    monkeypatch.setattr(
        "heldtospec.metric_loader.importlib",
        SimpleNamespace(import_module=lambda _name: module, reload=importlib.reload),
    )

    _load_metrics_from_package_or_module(module_name)

    restore.assert_called_once_with(module)


def test_invalid_config_metric_package_is_reported_without_loading(monkeypatch, caplog):
    config = RootConfig.model_construct(metric_packages=[None])
    monkeypatch.setattr(
        "heldtospec.metric_loader.discover_entry_points", lambda *_args, **_kwargs: ()
    )
    monkeypatch.setattr(
        "heldtospec.metric_loader._load_metrics_from_package_or_module", MagicMock()
    )

    discover_and_load_all_metrics(config)

    assert "Invalid package name" in caplog.text
