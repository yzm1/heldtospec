from unittest.mock import MagicMock, patch

import pytest

import quivra.scopes.strategies.registry as registry
from quivra.scopes.strategies.base import BaseScopeOptions, Scope
from quivra.scopes.strategies.registry import _SCOPE_REGISTRY, get_scope


class MockScope(Scope):
    scope_name = "mock_scope"
    options_model = BaseScopeOptions
    provides_capabilities = set()

    def validate_options_against_schema(self, *args, **kwargs):
        pass

    def generate_slices(self, *args, **kwargs):
        yield from []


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
    mock_ep = MagicMock()
    mock_ep.name = "mock_scope"
    mock_ep.load.return_value = MockScope
    mock_ep.group = "quivra.scopes"

    # Mock entry_points behavior based on Python version or library
    # entry_points(group="quivra.scopes") -> [mock_ep]

    with patch("quivra.scopes.strategies.registry.metadata.entry_points") as mock_eps:
        # Our code calls metadata.entry_points(group=ENTRY_POINT_GROUP), which on
        # the package's supported Python versions (3.10+) returns an iterable of
        # entry points directly.
        mock_eps.return_value = [mock_ep]

        scope = get_scope("mock_scope")
        assert isinstance(scope, MockScope)
        assert "mock_scope" in _SCOPE_REGISTRY


def test_custom_scope_name_is_accepted_by_analysis_task():
    """Registry-provided names must survive config parsing before discovery."""
    from quivra.config import AnalysisTask

    task = AnalysisTask(
        name="plugin_scope_task",
        dataset="source",
        scope="mock_scope",
        checks=[],
    )

    assert task.scope == "mock_scope"


def test_plugin_not_scope_subclass():
    """Test that plugins not inheriting from Scope are ignored."""

    class BadPlugin:
        pass

    mock_ep = MagicMock()
    mock_ep.name = "bad_scope"
    mock_ep.load.return_value = BadPlugin

    with patch("quivra.scopes.strategies.registry.metadata.entry_points") as mock_eps:
        # For simplicity, ensure any call returns this
        mock_eps.return_value = [mock_ep]

        # Should raise ConfigError because bad_scope is skipped and thus not found
        with pytest.raises(Exception) as exc:  # ConfigError
            get_scope("bad_scope")

        assert "Unknown scope name" in str(exc.value)
