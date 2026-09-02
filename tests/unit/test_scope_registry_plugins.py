from unittest.mock import MagicMock, patch

import pytest

import heldtospec.scopes.strategies.registry as registry
from heldtospec.errors import PluginLoadError
from heldtospec.plugin_contract import DiscoveredPlugin
from heldtospec.scopes.strategies.base import BaseScopeOptions, Scope
from heldtospec.scopes.strategies.registry import _SCOPE_REGISTRY, get_scope


class MockScope(Scope):
    scope_name = "mock_scope"
    options_model = BaseScopeOptions
    provides_capabilities = set()

    def validate_options_against_schema(self, *args, **kwargs):
        pass

    def generate_slices(self, *args, **kwargs):
        yield from []


def _plugin(name, loaded):
    entry_point = MagicMock()
    entry_point.load.return_value = loaded
    return DiscoveredPlugin(
        group="heldtospec.scopes",
        name=name,
        value=f"test:{name}",
        distribution="test-plugin",
        distribution_version="1.0",
        heldtospec_requirement="heldtospec>=0.3,<0.4",
        entry_point=entry_point,
    )


@pytest.fixture(autouse=True)
def reset_registry():
    # Store original state
    original_registry = _SCOPE_REGISTRY.copy()
    original_loaded = registry._PLUGINS_LOADED

    # Reset
    registry._PLUGINS_LOADED = False
    if "mock_scope" in _SCOPE_REGISTRY:
        del _SCOPE_REGISTRY["mock_scope"]

    yield

    # Restore
    _SCOPE_REGISTRY.clear()
    _SCOPE_REGISTRY.update(original_registry)
    registry._PLUGINS_LOADED = original_loaded


def test_load_plugin_success():
    """Test that a valid plugin is loaded and registered."""
    with patch(
        "heldtospec.scopes.strategies.registry.discover_entry_points",
        return_value=(_plugin("mock_scope", MockScope),),
    ):
        scope = get_scope("mock_scope")
        assert isinstance(scope, MockScope)
        assert "mock_scope" in _SCOPE_REGISTRY


def test_custom_scope_name_is_accepted_by_analysis_task():
    """Registry-provided names must survive config parsing before discovery."""
    from heldtospec.config import AnalysisTask

    task = AnalysisTask(
        name="plugin_scope_task",
        dataset="source",
        scope="mock_scope",
        checks=[],
    )

    assert task.scope == "mock_scope"


def test_plugin_not_scope_subclass_fails_closed():

    class BadPlugin:
        pass

    with patch(
        "heldtospec.scopes.strategies.registry.discover_entry_points",
        return_value=(_plugin("bad_scope", BadPlugin),),
    ):
        with pytest.raises(PluginLoadError, match="Scope subclass") as exc:
            get_scope("bad_scope")

        assert "bad_scope" in str(exc.value)
