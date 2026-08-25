from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from quivra.api import ValidationResult
from quivra.errors import PluginLoadError
from quivra.hooks.base import PipelineHook
from quivra.hooks.manager import HookManager
from quivra.ingest.base import DataSourceDefinition
from quivra.ingest.registry import DataSourceRegistry
from quivra.output.registry import OutputRegistry
from quivra.plugin_contract import DiscoveredPlugin


def _plugin(group, name, loaded):
    entry_point = MagicMock()
    entry_point.load.return_value = loaded
    return DiscoveredPlugin(
        group=group,
        name=name,
        value=f"test:{name}",
        distribution="test-plugin",
        distribution_version="1.0",
        quivra_requirement="quivra>=0.3,<0.4",
        entry_point=entry_point,
    )


class _SourcePlugin:
    def can_handle(self, source: DataSourceDefinition) -> bool:
        return source.alias == "owned"

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        return pl.LazyFrame({"value": [source.alias]})


def test_data_source_registry_uses_shared_discovery_and_stable_name():
    registry = DataSourceRegistry()
    source = MagicMock()
    source.alias = "owned"

    with patch(
        "quivra.ingest.registry.discover_entry_points",
        return_value=(_plugin("quivra.ingest", "source", _SourcePlugin),),
    ):
        name, implementation = registry.resolve_plugin(source)

    assert name == "source"
    assert isinstance(implementation, _SourcePlugin)


def test_data_source_plugin_contract_failure_is_not_silently_skipped():
    registry = DataSourceRegistry()

    class Invalid:
        pass

    with patch(
        "quivra.ingest.registry.discover_entry_points",
        return_value=(_plugin("quivra.ingest", "invalid", Invalid),),
    ):
        with pytest.raises(PluginLoadError, match="does not satisfy"):
            registry.discover_plugins()


def test_output_registry_uses_shared_discovery_and_validates_contract():
    class Target:
        def write(self, result: ValidationResult, config: dict) -> None:
            pass

    original_registry = OutputRegistry._registry.copy()
    original_loaded = OutputRegistry._plugins_loaded
    try:
        OutputRegistry._registry = {}
        OutputRegistry._plugins_loaded = False
        with patch(
            "quivra.output.registry.discover_entry_points",
            return_value=(_plugin("quivra.outputs", "target", Target),),
        ):
            OutputRegistry.load_plugins()
        assert OutputRegistry.get("target") is Target
    finally:
        OutputRegistry._registry = original_registry
        OutputRegistry._plugins_loaded = original_loaded


def test_hook_registry_uses_shared_discovery_and_validates_contract():
    class Hook(PipelineHook):
        pass

    with patch(
        "quivra.hooks.manager.discover_entry_points",
        return_value=(_plugin("quivra.hooks", "hook", Hook),),
    ):
        manager = HookManager()
    assert isinstance(manager.hooks[0], Hook)

    with patch(
        "quivra.hooks.manager.discover_entry_points",
        return_value=(_plugin("quivra.hooks", "bad", object),),
    ):
        with pytest.raises(PluginLoadError, match="PipelineHook subclass"):
            HookManager()
